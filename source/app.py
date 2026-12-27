"""
Main Backend Application for Pero Arctic
Built with aiohttp. Handles REST APIs, WebSocket streaming,
multi-page document compilation, and Grbl 1.3a machine control.
"""

import os
import sys
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
if hasattr(sys.stderr, 'reconfigure'):
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')
import json
import math
import threading
from concurrent.futures import ThreadPoolExecutor
from copy import copy
import tempfile
import re
import time
import asyncio
import base64
import io
import zipfile
import xml.etree.ElementTree as ET
try:
    import pypdf
except ImportError:
    pypdf = None
from typing import Dict, Any, Set, Optional
from aiohttp import web, WSMsgType
from gcode_engine import calculate as calculate_print_job
from stroke_motion import glyph_map
from page_geometry import text_reference_anchor
from text_layout_cache import TextLayoutCache
_connection_lock = asyncio.Lock()
_layout_worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix='page-layout')
MAX_UPLOAD = 64 * 1024 * 1024
MAX_DOCX_XML = 32 * 1024 * 1024
MAX_DOCUMENT_IMAGES = 32 * 1024 * 1024


class DocumentImageLimit(ValueError):
    """Image expansion must stop before creating more encoded copies."""


def _check_image_size(total):
    if total > MAX_DOCUMENT_IMAGES:
        raise DocumentImageLimit('Иллюстрации занимают больше 32 МБ. Разделите документ на части.')

from serial_engine import engine as serial_engine, SerialEngine
from font_engine import FontEngine, paper_guides
from image_engine import ImageEngine
from gcode_engine import GCodeEngine


if getattr(sys, 'frozen', False) and hasattr(sys, '_MEIPASS'):
    BASE_DIR = sys._MEIPASS
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))

FONTS_DIR = os.path.join(BASE_DIR, "fonts")
USER_FONTS_DIR = os.path.join(os.path.dirname(sys.executable) if getattr(sys, 'frozen', False) else BASE_DIR, "user_fonts")
STATIC_DIR = os.path.join(BASE_DIR, "static")

font_engine = FontEngine(FONTS_DIR, USER_FONTS_DIR)
image_engine = ImageEngine()
gcode_engine = GCodeEngine()
text_layout_cache = TextLayoutCache()

ws_clients: Set[web.WebSocketResponse] = set()


async def broadcast_ws(msg_type: str, data: Any):
    if not ws_clients:
        return
    payload = json.dumps({"type": msg_type, "data": data}, ensure_ascii=False)
    closed = set()
    for ws in ws_clients:
        if ws.closed:
            closed.add(ws)
            continue
        try:
            await ws.send_str(payload)
        except Exception:
            closed.add(ws)
    for c in closed:
        ws_clients.discard(c)


main_loop: Optional[asyncio.AbstractEventLoop] = None

def broadcast_threadsafe(msg_type: str, data: Any):
    global main_loop
    if main_loop and main_loop.is_running():
        try:
            asyncio.run_coroutine_threadsafe(broadcast_ws(msg_type, data), main_loop)
        except Exception:
            pass

def on_machine_status(status):
    broadcast_threadsafe("status", status)

def on_machine_log(log_type, message):
    broadcast_threadsafe("log", {"type": log_type, "message": message})

def on_machine_progress(progress):
    broadcast_threadsafe("progress", progress)

def on_machine_job_completed():
    relative_job = getattr(serial_engine, 'relative_job', None)
    receipt=job_session.last_result if 'job_session' in globals() else None
    if relative_job:
        broadcast_threadsafe('relative_job_completed', {'kind': relative_job,'receipt':receipt})
    else:
        broadcast_threadsafe("job_completed", {'receipt':receipt})

serial_engine.on_status = on_machine_status
serial_engine.on_log = on_machine_log
serial_engine.on_progress = on_machine_progress
serial_engine.on_job_completed = on_machine_job_completed


# --- Handlers ---

async def handle_ws(request: web.Request):
    ws = web.WebSocketResponse()
    await ws.prepare(request)
    ws_clients.add(ws)
    
    await ws.send_str(json.dumps({
        "type": "status",
        "data": machine_snapshot()
    }, ensure_ascii=False))
    
    try:
        async for msg in ws:
            if msg.type == WSMsgType.TEXT:
                try:
                    data = json.loads(msg.data)
                    cmd = data.get("action")
                    if cmd == "ping":
                        await ws.send_str(json.dumps({"type": "pong"}))
                except Exception:
                    pass
    finally:
        ws_clients.discard(ws)
    return ws


async def api_ports(request: web.Request):
    return web.json_response(SerialEngine.list_ports())


def _machine_error(message, status=409):
    return web.json_response({"success": False, "error": message}, status=status)


async def _machine_body(request, *, allow_empty=False):
    try:
        body = await request.json()
    except ValueError:
        if allow_empty and not await request.read():
            return {}
        body = None
    if not isinstance(body, dict):
        raise web.HTTPBadRequest(text=json.dumps({"success": False, "error": "Проверьте параметры команды."}),
                                 content_type="application/json")
    return body


def _machine_busy():
    if getattr(globals().get('plot_bridge'), 'active', False):
        return _machine_error('Сначала завершите приём команд с другого компьютера.')
    if getattr(globals().get('device_driver'), 'active', False):
        return _machine_error('Завершите задание другого контроллера.')
    if serial_engine.is_streaming or job_session.phase == 'running':
        return _machine_error("Сначала завершите подготовку или печать.")
    if _connection_lock.locked() or serial_engine.releasing:
        return _machine_error("Дождитесь завершения предыдущей команды.")
    return None


async def api_connect(request: web.Request):
    body = await _machine_body(request)
    busy = _machine_busy()
    if busy is not None:
        return busy
    port = body.get("port")
    try:
        baud = int(body.get("baud", 115200))
    except (ValueError, TypeError, OverflowError):
        baud = 0
    if not isinstance(port, str) or not port or baud <= 0 or (
            sys.platform == 'win32' and not re.fullmatch(r'COM[1-9]\d*', port, re.I)):
        return _machine_error("Проверьте порт и скорость подключения.", 400)
    async with _connection_lock:
        if globals().get('usb_recovery'):usb_recovery.stop()
        ok = await asyncio.to_thread(serial_engine.connect, port, baud)
    return web.json_response({"success": ok, "error": serial_engine.last_error, "status": serial_engine.get_status()})


async def api_disconnect(request: web.Request):
    if request.can_read_body:
        body=await _machine_body(request)
        if body.get('virtual_only') is True and not getattr(serial_engine,'virtual',False):
            return _machine_error('Виртуальный плоттер уже отключён.')
    busy = _machine_busy()
    if busy is not None:
        return busy
    async with _connection_lock:
        if globals().get('usb_recovery'):usb_recovery.stop()
        if getattr(serial_engine,'virtual',False):
            import virtual_plotter
            await asyncio.to_thread(virtual_plotter.detach,sys.modules[__name__])
        else:
            await asyncio.to_thread(serial_engine.disconnect)
    return web.json_response({"success": True, "status": serial_engine.get_status(),"phase":job_session.phase})


def machine_snapshot():
    status=serial_engine.get_status()
    status['session']=job_session.describe()
    return status

async def api_status(request: web.Request):
    return web.json_response(machine_snapshot())


async def _manual_action(operation, *, settings_only=False, extra=None, source=None):
    """Keep normal work serialized, without making Stop queue behind a serial read."""
    busy = _machine_busy()
    if busy is not None:
        return busy
    if not settings_only and not serial_engine.is_connected:
        return _machine_error("Сначала подключите плоттер.")
    generation = serial_engine.stop_generation
    expected = serial_engine.link_id if serial_engine.is_connected else None
    if source and 'link' in source and source['link'] != expected:
        return _machine_error("Подключение изменилось. Проверьте положение перед командой.")

    def invoke():
        with serial_engine._lock:
            if (generation != serial_engine.stop_generation or serial_engine.releasing
                    or not serial_engine.is_connected or serial_engine.link_id != expected):
                return False
            return operation()

    async with _connection_lock:
        try:
            ok = operation() if settings_only else await asyncio.to_thread(invoke)
        except (ValueError, TypeError, OverflowError):
            return _machine_error("Проверьте параметры команды.", 400)
        if generation != serial_engine.stop_generation:
            return _machine_error("Команда отменена аварийным стопом.")
        data = {"success": bool(ok), **(extra or {})}
        if not ok:
            data["error"] = serial_engine.manual_error or "Контроллер не подтвердил команду."
        return web.json_response(data, status=200 if ok else 409)


async def _manual_command(command, source=None):
    if not isinstance(command, str) or not command.strip():
        return _machine_error("Введите команду.", 400)
    extra = {}

    def send():
        response = serial_engine.send_command(command)
        ok = serial_engine.command_accepted(command, response)
        extra.update(response=response, status=serial_engine.get_status())
        return ok

    return await _manual_action(send, extra=extra, source=source)


async def api_jog(request: web.Request):
    body = await _machine_body(request)
    if "raw_cmd" in body:
        return await _manual_command(body["raw_cmd"], body)
    def move():
        from print_origin import Controller
        from print_preflight import check_jog
        from math import isfinite
        dx,dy,dz=(float(body.get(k,0)) for k in ('dx','dy','dz'))
        if not all(map(isfinite,(dx,dy,dz))):
            raise ValueError('Проверьте смещение.')
        try:
            if 'link' in body and body['link']!=serial_engine.link_id:
                raise ValueError('Подключение изменилось. Проверьте положение перед шагом.')
            if serial_engine.travel_limits and (dx or dy):
                ctrl=Controller(serial_engine,serial_engine.stop_generation)
                ctrl.status(check_limits=True)
                check_jog(serial_engine,dx,dy)
                ctrl.check()
        except (ValueError,OSError) as exc:
            serial_engine.manual_error=str(exc)
            return False
        return serial_engine.jog(dx,dy,dz,float(body.get('feed',8000)))
    return await _manual_action(move, source=body)


async def api_pen(request: web.Request):
    import math
    body = await _machine_body(request)
    action = body.get("action")
    if action not in (None, "up", "down"):
        return _machine_error("Выберите подъём или опускание пера.", 400)
    extra = {}

    def apply():
        up = float(body.get("up_z", serial_engine.pen_up_z))
        down = float(body.get("down_z", serial_engine.pen_down_z))
        if not math.isfinite(up) or not math.isfinite(down):
            raise ValueError
        serial_engine.pen_up_z, serial_engine.pen_down_z = up, down
        ok = True
        if action == "down":
            ok = serial_engine.pen_down()
        elif action == "up":
            ok = serial_engine.pen_up()
        extra.update(pen_down=serial_engine.is_pen_down, pen_up_z=up, pen_down_z=down,
                     is_streaming=serial_engine.is_streaming)
        return ok

    return await _manual_action(apply, settings_only=action is None, extra=extra, source=body)


async def api_zero(request: web.Request):
    body = await _machine_body(request)
    return await _manual_action(lambda: serial_engine.set_zero(body.get("axes", "XYZ")), source=body)


async def api_return_zero(request: web.Request):
    body = await _machine_body(request)
    return await _manual_action(lambda: serial_engine.return_to_zero(float(body.get("feed", 8000))), source=body)


async def api_unlock(request: web.Request):
    body = await _machine_body(request, allow_empty=True)
    return await _manual_action(serial_engine.unlock, source=body)


async def api_soft_reset(request: web.Request):
    body = await _machine_body(request, allow_empty=True)
    return await _manual_action(serial_engine.soft_reset, source=body)


async def api_fonts(request: web.Request):
    font_engine.load_all_fonts()
    return web.json_response(font_engine.list_fonts())


async def api_get_font(request: web.Request):
    fid = request.match_info["font_id"]
    f = font_engine.get_font(fid)
    if not f:
        return web.json_response({"error": "Font not found"}, status=404)
    return web.json_response(f)


async def api_save_font(request: web.Request):
    body = await request.json()
    try:
        fid = font_engine.save_user_font(body)
    except ValueError as exc:
        return web.json_response({"success": False, "error": str(exc)}, status=400)
    return web.json_response({"success": True, "font_id": fid})


async def api_compile_document(request: web.Request):
    session=globals().get('job_session')
    controller=(serial_engine.serial_port,serial_engine.virtual,session.token() if session else None)
    body = await request.json()
    if not isinstance(body, dict):
        return web.json_response({'success': False, 'error': 'Ожидался документ.'}, status=400)
    # Keep one ordered layout queue so the layout cache stays effective and the
    # event loop can dispatch the stop command while a large page is rendering.
    fonts = copy(font_engine)
    fonts.layout_owner = font_engine
    fonts.fonts = font_engine.fonts.copy()
    skew = copy(globals().get('paper_skew'))
    try:
        response = await asyncio.get_running_loop().run_in_executor(
            _layout_worker, _compile_document, body, fonts, skew)
    except (ValueError, TypeError, OverflowError) as error:
        return web.json_response({'success': False, 'error': str(error)}, status=400)
    # Only the control thread may update the live pen. In particular, a preview
    # of another page cannot change an active job's settings.
    if (response.status == 200 and not body.get('view_only') and not serial_engine.is_streaming
            and controller==(serial_engine.serial_port,serial_engine.virtual,session.token() if session else None)
            and not _connection_lock.locked() and getattr(globals().get('job_session'), 'phase', None) != 'running'):
        machine = body.get('machine', {})
        serial_engine.pen_up_z = float(machine.get('pen_up_z', 0))
        serial_engine.pen_down_z = float(machine.get('pen_down_z', 5))
        serial_engine.pen_speed = float(machine.get('pen_speed', 8000))
    return response


def _compile_document(body, font_engine, skew, *, layers=False, export_only=False):
    if 'export_intervals' in body and (body.get('editor_response') is True or body.get('view_only') or layers):
        raise ValueError('Диапазон штрихов требует полного расчёта страницы.')
    if any(not isinstance(body.get(key, {}), dict)
           for key in ('page', 'text', 'machine', 'realism')):
        raise ValueError('Проверьте параметры документа и плоттера.')
    for key in ('images', 'formulas', 'graphs', 'sketches', 'tables', 'code_blocks'):
        values = body.get(key, [])
        if not isinstance(values, list) or not all(isinstance(item, dict) for item in values):
            raise ValueError('Проверьте формат объектов на листе.')
    # Document settings
    page = body.get("page", {})
    if page.get('placement_invalid'):
        raise ValueError('Перепроверьте ноль листа и начальную строку после изменения разметки.')
    p_preset = page.get("preset", "A4")
    p_width = float(page.get("width", 210.0))
    p_height = float(page.get("height", 297.0))
    m_left = float(page.get("margin_left", 20.0))
    m_top = float(page.get("margin_top", 20.0))
    m_right = float(page.get("margin_right", 15.0))
    m_bottom = float(page.get("margin_bottom", 20.0))
    is_double_page = (p_preset == "NOTEBOOK_DOUBLE" or bool(page.get("is_double_page", False)))
    
    # Text settings
    text_data = body.get("text", {})
    content = text_data.get("content", "")
    font_id = text_data.get("font_id", "font_01")
    font_size = float(text_data.get("size", 8.0))
    line_spacing = float(text_data.get("line_spacing", 12.0))
    humanize = text_data.get("humanize", {})
    if not (0 < p_width <= 2000 and 0 < p_height <= 2000 and 0 < font_size <= 500
            and 0 < line_spacing <= 2000 and all(math.isfinite(n) for n in (m_left, m_top, m_right, m_bottom))):
        raise ValueError('Проверьте размеры листа, полей, букв и интервала.')
    if not isinstance(content, str) or not isinstance(font_id, str) or not isinstance(humanize, dict):
        raise ValueError('Проверьте текст и параметры почерка.')
    
    # Selected active page index (0-based)
    active_page_idx = int(body.get("active_page_idx", 0))
    
    # Images
    import photo_studio
    images = body.get("images", [])
    obstacles = []
    page_images = {}
    
    for image_number,img in enumerate(images,1):
        image_page = img.get("page", 0)
        if isinstance(image_page, bool) or not isinstance(image_page, int) or not 0 <= image_page < 10000:image_page = 0
        ix = float(img.get("x", 50.0))
        iy = float(img.get("y", 50.0))
        iw = float(img.get("width", 50.0))
        ih = float(img.get("height", 50.0))
        wrap = img.get("wrap", True)
        wrap_m = float(img.get("wrap_margin", 4.0))
        if not (0 < iw <= 1000 and 0 < ih <= 1000 and all(math.isfinite(n) for n in (ix, iy, wrap_m))):
            raise ValueError('Проверьте размер и координаты изображения.')
        
        page_images.setdefault(image_page, []).append((img, ix, iy, iw, ih, image_number))
        if wrap:
            obstacles.append({
                "x": ix, "y": iy, "width": iw, "height": ih + photo_studio.caption_height(img), "wrap_margin": wrap_m, "page": image_page
            })
            
    def object_page(item):
        idx = item.get('page',0)
        return idx if type(idx) is int and 0 <= idx < 10000 else 0

    # Formula blocks placed on page
    font = font_engine.get_font(font_id)
    active_glyphs = font.get("glyphs") if font else None
    cap_h = font.get("cap_height", 20.0) if font else 20.0

    formulas = body.get("formulas", [])
    formula_pages = {}
    humanize={**humanize,'variant_cycle':int((body.get('realism') or {}).get('variant_cycle',0)),
              'ink_studio':(body.get('realism') or {}).get('ink_studio',{})}
    from ink_studio import formula_options
    formula_humanize = formula_options(font, font_engine.fonts, body.get('realism',{}), humanize)
    object_previews = {}
    for f in formulas:
        fx = float(f.get("x", 30.0))
        fy = float(f.get("y", 30.0))
        fh = float(f.get("height", 12.0))
        flatex = f.get("latex", "")
        fwrap = bool(f.get("wrap", True))
        fwrap_m = float(f.get("wrap_margin", 3.0))
        fstroke_w = float(f.get("stroke_width", 0.35))
        if flatex:
            try:
                from formula_engine import formula_engine
                f_res = formula_engine.render_latex(
                    flatex,
                    target_height_mm=fh,
                    x_mm=fx,
                    y_mm=fy,
                    font_glyphs=active_glyphs,
                    cap_height=cap_h,
                    stroke_width_mm=fstroke_w,humanize=formula_humanize
                )
                if f_res.get("success") and f_res.get("strokes"):
                    formula_pages.setdefault(object_page(f),[]).extend(f_res["strokes"])
                    object_previews[f.get("id", "")] = {"width": f_res["width_mm"], "height": f_res["height_mm"],
                        "strokes": [[[pt[0]-fx, pt[1]-fy] for pt in st] for st in f_res["strokes"]]}
                    if fwrap:
                        obstacles.append({
                            "x": fx, "y": fy,
                            "width": f_res.get("width_mm", 40.0),
                            "height": f_res.get("height_mm", fh),
                            "wrap_margin": fwrap_m, "page": object_page(f)
                        })
            except Exception as e:
                print(f"Error rendering formula block: {e}")

    # Graph blocks placed on page
    graphs = body.get("graphs", [])
    graph_pages = {}
    for g in graphs:
        gx = float(g.get("x", 30.0))
        gy = float(g.get("y", 30.0))
        gw = float(g.get("width", 60.0))
        gh = float(g.get("height", 45.0))
        gexpr = g.get("expr", "")
        gwrap = bool(g.get("wrap", True))
        gwrap_m = float(g.get("wrap_margin", 3.0))
        if gexpr:
            try:
                from graph_engine import graph_engine
                g_res = graph_engine.render_graph(
                    expr=gexpr,
                    x_min=float(g.get("x_min", -5.0)),
                    x_max=float(g.get("x_max", 5.0)),
                    y_min=float(g["y_min"]) if g.get("y_min") is not None and str(g["y_min"]).strip() != "" else None,
                    y_max=float(g["y_max"]) if g.get("y_max") is not None and str(g["y_max"]).strip() != "" else None,
                    width_mm=gw,
                    height_mm=gh,
                    show_axes=bool(g.get("show_axes", True)),
                    show_grid=bool(g.get("show_ticks", g.get("show_grid", False))),
                    show_arrows=bool(g.get("show_arrows", True)),
                    show_labels=bool(g.get("show_labels", True)),
                    x_mm=gx,
                    y_mm=gy,
                    font_glyphs=active_glyphs
                )
                if g_res.get("success") and g_res.get("strokes"):
                    graph_pages.setdefault(object_page(g),[]).extend(g_res["strokes"])
                    object_previews[g.get("id", "")] = {"width": gw, "height": gh,
                        "strokes": [[[pt[0]-gx, pt[1]-gy] for pt in st] for st in g_res["strokes"]]}
                    if gwrap:
                        obstacles.append({
                            "x": gx, "y": gy,
                            "width": gw, "height": gh,
                            "wrap_margin": gwrap_m, "page": object_page(g)
                        })
            except Exception as e:
                print(f"Error rendering graph block: {e}")

    # Hand-drawn sketches / custom formula drawings placed on page
    sketches = body.get("sketches", [])
    sketch_pages = {}
    template_pages = {}
    for sk in sketches:
        sx = float(sk.get("x", 30.0))
        sy = float(sk.get("y", 30.0))
        sw = float(sk.get("width", 50.0))
        sh = float(sk.get("height", 30.0))
        orig_w = float(sk.get("orig_width", sw) or sw)
        orig_h = float(sk.get("orig_height", sh) or sh)
        raw_strokes = sk.get("strokes", [])
        swrap = bool(sk.get("wrap", True))
        swrap_m = float(sk.get("wrap_margin", 3.0))
        scale_x = (sw / orig_w) if orig_w > 0 else 1.0
        scale_y = (sh / orig_h) if orig_h > 0 else 1.0
        min_x = float(sk.get("min_x", 0.0))
        min_y = float(sk.get("min_y", 0.0))

        guide = isinstance(sk.get('vector'),dict) and sk['vector'].get('guide') is True
        out_page = (template_pages if guide else sketch_pages).setdefault(object_page(sk),[])
        for st in raw_strokes:
            if not st:
                continue
            scaled_st = []
            for pt in st:
                px = sx + (float(pt[0]) - min_x) * scale_x
                py = sy + (float(pt[1]) - min_y) * scale_y
                scaled_st.append([round(px, 3), round(py, 3)])
            if len(scaled_st) >= 2:
                out_page.append(scaled_st)

        if swrap and raw_strokes:
            obstacles.append({
                "x": sx, "y": sy,
                "width": sw, "height": sh,
                "wrap_margin": swrap_m, "page": object_page(sk)
            })

    # Table blocks placed on page
    from table_engine import table_engine
    table_pages = table_engine.layout_pages(body.get("tables", []), active_glyphs, cap_h, obstacles, page)

    # Code blocks placed on page
    code_blocks = body.get("code_blocks", [])
    code_pages = {}
    for cb in code_blocks:
        cx = float(cb.get("x", 25.0))
        cy = float(cb.get("y", 25.0))
        ctext = cb.get("code_text", "")
        clang = cb.get("lang", "python")
        cwrap = bool(cb.get("wrap", True))
        cwrap_m = float(cb.get("wrap_margin", 3.0))
        cborder = bool(cb.get("show_border", True))
        clinenums = bool(cb.get("show_line_numbers", True))
        cfont_size = float(cb.get("font_size_mm", 5.5))
        cline_spacing = float(cb.get("line_spacing_mm", 7.5))
        if ctext:
            try:
                from code_engine import code_engine
                c_res = code_engine.render_code_block(
                    code_text=ctext,
                    lang=clang,
                    x_mm=cx,
                    y_mm=cy,
                    font_glyphs=active_glyphs,
                    cap_height=cap_h,
                    font_size_mm=cfont_size,
                    line_spacing_mm=cline_spacing,
                    show_border=cborder,
                    show_line_numbers=clinenums
                )
                if c_res.get("success") and c_res.get("strokes"):
                    code_pages.setdefault(object_page(cb),[]).extend(c_res["strokes"])
                    if cwrap:
                        obstacles.append({
                            "x": cx, "y": cy,
                            "width": c_res.get("width_mm", 70.0),
                            "height": c_res.get("height_mm", 40.0),
                            "wrap_margin": cwrap_m, "page": object_page(cb)
                        })
            except Exception as e:
                print(f"Error rendering code block: {e}")

    from problem_layout import render_problem_layout
    try:
        problem_strokes, problem_obstacles, problem_preview = render_problem_layout(
            body.get('problem_layout'), font_engine, font_id, font_size, line_spacing,
            p_width, p_height, m_left, m_top, m_right, m_bottom, is_double_page, body.get("realism",{}),body.get("text",{}).get("humanize",{}))
    except (ValueError, TypeError) as e:
        return web.json_response({'success': False, 'error': str(e)}, status=400)
    obstacles.extend(problem_obstacles)

    # Layout text across pages with realism parameters
    realism = dict(body.get("realism", {}))
    realism.pop('_first_rule_mm',None)
    problem_config=body.get('problem_layout') or {}
    layout_top=max(0,min(60,float(problem_config.get('top_margin',min(m_top,5))))) if problem_config.get('enabled') else m_top
    guides=paper_guides(page,realism,layout_top,p_height-m_bottom)
    if guides:
        realism['_guide_origin']=guides.start
        if guides.resume is not None:
            realism['_first_rule_mm']=guides.resume
    for obstacle in obstacles:
        obstacle.setdefault("page", active_page_idx)
    try:
        layout_settings = (font_id, font_size, line_spacing, p_width, p_height,
                           m_left, layout_top, m_right, m_bottom, is_double_page)
        all_pages_strokes, lines_by_page = text_layout_cache.layout(
            font_engine, font, content, layout_settings, obstacles, humanize, realism,
            defer_ink=TextLayoutCache.defer_for(content),
        )
    except ValueError as exc:
        return web.json_response({'success':False,'error':str(exc)},status=400)

    if body.get('picture_anchors') is True and body.get('view_only') is True and not layers:
        import picture_spaces
        return web.json_response(picture_spaces.text_positions(lines_by_page))
    if body.get('writing_index') is True and body.get('view_only') is True and not layers:
        from handwriting_breaks import document_index
        return web.json_response(document_index(lines_by_page))
    objects = (page_images,table_pages,formula_pages,graph_pages,sketch_pages,code_pages)
    total_pages = max(len(all_pages_strokes), max(template_pages,default=0)+1, *(max(pages, default=0)+1 for pages in objects))
    active_page_idx = max(0, min(active_page_idx, total_pages - 1))
    formula_strokes,graph_strokes,sketch_strokes,code_strokes = (
        pages.get(active_page_idx,[]) for pages in objects[2:])
    table_strokes, table_missing = table_engine.render_page(table_pages.get(active_page_idx, ()))
    image_strokes = []
    for img, ix, iy, iw, ih, image_number in page_images.get(active_page_idx, ()):
        if img.get('cutout') is True:
            from sheet_export import cutout_label
            image_strokes.extend(cutout_label(ix,iy,iw,ih,image_number))
            continue
        b64 = img.get("base64", "")
        if b64:
            if "," in b64: b64 = b64.split(",")[1]
            try:
                raw_bytes = base64.b64decode(b64)
                st = image_engine.process_image(
                    raw_bytes, ix, iy, iw, ih,
                    mode=img.get("mode", "contour"),
                    hatch_angle_deg=float(img.get("hatch_angle", 45.0)),
                    hatch_spacing_mm=float(img.get("hatch_spacing", 1.2)),
                    contrast=float(img.get("contrast", 1.4)),
                    brightness=float(img.get("brightness", 1.0)),
                    invert=bool(img.get("invert", False)),
                    threshold=int(img.get("threshold", 100)),
                    min_detail_mm=float(img.get("min_detail", 1.2)),
                    smoothing=float(img.get("smoothing", 0.35))
                )
                image_strokes.extend(st)
            except Exception as e:
                print(f"Error processing image: {e}")
        labels = img.get("label_strokes")
        if isinstance(labels, list):
            for stroke in labels:
                try:
                    points = [(float(x), float(y)) for x, y in stroke]
                except (TypeError, ValueError):
                    continue
                if len(points) >= 2 and all(0 <= x <= 1 and 0 <= y <= 1 for x, y in points):
                    image_strokes.append([[ix + x * iw, iy + y * ih] for x, y in points])
        image_strokes.extend(photo_studio.caption_strokes(img, active_glyphs, cap_h))

    # Page strokes for current active page
    current_text_strokes = all_pages_strokes[active_page_idx] if active_page_idx < len(all_pages_strokes) else []
    current_page_strokes = (problem_strokes if active_page_idx == 0 else []) + current_text_strokes + image_strokes + formula_strokes + graph_strokes + sketch_strokes + table_strokes + code_strokes
    current_page_lines = lines_by_page.get(active_page_idx, [])
    glyph_lines = current_page_lines
    if active_page_idx == 0 and problem_preview:
        glyph_lines = [
            *(line for layer in problem_preview['text_layers'] for line in layer['lines']),
            *current_page_lines,
        ]
    missing_glyphs = list(dict.fromkeys(
        char for line in glyph_lines for char in line.get('missing_glyphs', ())
    ))
    
    missing_glyphs = list(dict.fromkeys(missing_glyphs + table_missing))

    if layers:
        return dict(total_pages=total_pages,active=active_page_idx,strokes=current_page_strokes,
                    ink_start=len(problem_strokes) if active_page_idx == 0 else 0,
                    ink_count=len(current_text_strokes),
                    templates=template_pages.get(active_page_idx,[]),
                    width=p_width,height=p_height,missing=missing_glyphs)

    # Machine speeds & trajectory ordering
    machine = body.get("machine", {})
    feed_rate = float(machine.get("feed_rate", 8000.0))
    travel_speed = float(machine.get("travel_speed", 10000.0))
    pen_up_z = float(machine.get("pen_up_z", 0.0))
    pen_down_z = float(machine.get("pen_down_z", 5.0))
    job_engine = copy(gcode_engine)
    job_engine.pen_speed = float(machine.get('pen_speed', job_engine.pen_speed))
    
    # In natural handwriting mode (default), strokes MUST print line-by-line, top-to-bottom.
    order_mode = machine.get("order_mode", "natural")
    should_optimize = order_mode!="serpentine" and ((order_mode == "tsp") or bool(machine.get("optimize_path", False)))
    problem_prefix = problem_strokes if active_page_idx == 0 else []
    line_ranges = [
        (len(problem_prefix) + int(line.get('stroke_start', 0)),
         len(problem_prefix) + int(line.get('stroke_end', 0)))
        for line in current_page_lines
        if line.get('stroke_end', 0) > line.get('stroke_start', 0)
    ] if order_mode == "serpentine" else []
    ordered_strokes = (problem_prefix + current_text_strokes + image_strokes + formula_strokes
                       + graph_strokes + sketch_strokes + table_strokes + code_strokes)

    try:
        angle = int(page.get("rotation", 0))
        if angle not in (0, 90, 180, 270):
            raise ValueError("Поворот должен быть 0, 90, 180 или 270 градусов")
    except (TypeError, ValueError) as e:
        return web.json_response({"success": False, "error": str(e)}, status=400)
    print_width, print_height = (p_height, p_width) if angle in (90, 270) else (p_width, p_height)
    # Keep the first baseline, but leave center/right alignment as an offset from X0.
    reference_lines=[]
    if active_page_idx==0 and problem_preview:
        for layer in problem_preview.get('text_layers',[]):reference_lines.extend(layer.get('lines',[]))
    reference_lines.extend(current_page_lines)
    reference_anchor = text_reference_anchor(reference_lines, m_left, layout_top + font_size,
                                             p_width, is_double_page)
    origin_y=0.0
    initial_y = None
    first_letter = None
    first_ink = page.get('zero_at_first_stroke') is True
    if first_ink and any(page.get(k) for k in ('zero_on_baseline','zero_at_first_line_x','grid_zero')):
        raise ValueError('Первый штрих нельзя совместить с другим нулём листа.')
    if page.get('zero_on_baseline') and not page.get('grid_zero'):
        angle=int(page.get('rotation',0))
        if angle not in (0,180):
            return web.json_response({'success':False,'error':'Ноль Y по первой строке доступен при повороте 0° или 180°. Выберите этот поворот либо отключите режим нуля по строке.'},status=400)
        baseline=layout_top+font_size
        if guides:
            baseline=guides.resume if active_page_idx==0 and guides.resume is not None else guides.start
        origin_y=baseline if angle==0 else p_height-baseline
        initial_y = origin_y
    origin_x=0.0
    if page.get('zero_at_first_line_x') and not page.get('grid_zero'):
        angle=int(page.get('rotation',0))
        if angle not in (0,180):
            return web.json_response({'success':False,'error':'Точка начала первой строки поддерживает поворот 0°/180°. Для 90°/270° выберите отсчёт X от края листа.'},status=400)
        origin_x=reference_anchor['x'] if angle==0 else p_width-reference_anchor['x']
        if page.get('zero_on_baseline'):
            desired_y=reference_anchor['y'] if angle==0 else p_height-reference_anchor['y']
        else:desired_y=origin_y
        first_letter = (origin_x, desired_y)
        origin_y=desired_y
    grid_zero = page.get('grid_zero')
    if grid_zero:
        if not isinstance(grid_zero,dict):
            raise ValueError('Проверьте выбранное пересечение сетки.')
        from precision import number
        pitch = number(grid_zero.get('pitch'),1,50)
        column = number(grid_zero.get('column'),0,2000)
        row = number(grid_zero.get('row'),0,2000)
        if not column.is_integer() or not row.is_integer() or column*pitch>p_width or row*pitch>p_height:
            raise ValueError('Начало отсчёта должно быть на пересечении сетки внутри листа.')
        x,y = column*pitch,row*pitch
        origin_x,origin_y = {0:(x,y),90:(p_height-y,x),180:(p_width-x,p_height-y),270:(y,p_width-x)}[angle]
        initial_y,first_letter = None,(origin_x,origin_y)
    skew_angle = skew.angle if skew and skew.active else 0
    try:
        print_strokes, gcode_lines, stats = calculate_print_job(
            ordered_strokes, job_engine, feed_rate, travel_speed, pen_up_z, pen_down_z,
            optimize=should_optimize, rotation=angle, width=p_width, height=p_height,
            initial_y=initial_y, first_letter=first_letter, skew=skew_angle, line_ranges=line_ranges,
            calibration=skew, sheet_size=(print_width,print_height), sheet_origin=(origin_x,origin_y),
            zero_at_first_stroke=first_ink,
            motion=machine.get('motion'), glyphs=glyph_map(current_page_lines,content,len(problem_prefix)),
        )
    except ValueError as error:
        return web.json_response({"success": False, "error": str(error)}, status=400)

    stats.update(source_points=sum(len(st) for st in ordered_strokes),prepared_points=sum(len(st) for st in print_strokes),order_mode=order_mode,print_width=print_width, print_height=print_height, rotation=int(page.get("rotation", 0)))
    math_inputs={region.get('latex') for line in current_page_lines for region in line.get('formula_regions',())}
    math_inputs.update(f.get('latex') for f in formulas if object_page(f)==active_page_idx)
    if math_inputs:
        from formula_engine import formula_warnings
        flagged=[]
        for expression in sorted(raw for raw in math_inputs if isinstance(raw,str) and raw):
            unknown=formula_warnings(expression)
            if unknown:
                flagged.append({'expression':expression[:180], 'items':unknown[:12]})
            if len(flagged)>=12:
                break
        if flagged:
            stats['formula_warnings']=flagged
    if first_ink and 'first_ink_origin' in stats:
        origin_x,origin_y=stats['first_ink_origin']
        x,y={0:(origin_x,origin_y),90:(origin_y,p_height-origin_x),
             180:(p_width-origin_x,p_height-origin_y),270:(p_width-origin_y,origin_x)}[angle]
        reference_anchor={'x':x,'y':y}
    stats['print_origin_x']=origin_x
    stats['reference_anchor']=reference_anchor
    if grid_zero:
        stats.update(grid_zero=grid_zero,reference_anchor={'x':x,'y':y})
    stats['print_origin_y']=origin_y
    stats['zero_on_baseline']=bool(page.get('zero_on_baseline')) and not grid_zero
    stats['paper_skew_degrees']=skew_angle
    if skew and skew.active and skew.grid:
        stats['calibrated_pitch'] = skew.grid['pitch']
    if skew and skew.active and skew.grid and not body.get('view_only'):
        pitch = float(body.get('realism',{}).get('_guide_origin',0))
        step = float(body.get('realism',{}).get('_guide_step',0))
        if abs(skew.grid['pitch']-pitch)>.001 or min(abs(step-pitch),abs(step-2*pitch))>.001:
            return web.json_response(dict(success=False,error='Верните размер клетки и письмо по линиям или отключите калибровку сетки.'),status=400)
    if missing_glyphs:
        stats.update(missing_glyphs={
            'font_id': font.get('id', font_id),
            'font_name': font.get('name') or font_id,
            'characters': missing_glyphs,
        }, total_lines=0)
        # Keep the sheet preview, but never offer its substitute strokes as a print job.
        gcode_lines = []
    elif 'print_timing' in globals() and not export_only:
        print_timing.remember(gcode_lines, stats, print_timing.profile(serial_engine,machine), machine)
    first_layout_line = next((line for group in lines_by_page.values() for line in group), {})
    result = {
        "success": True,
        "effective_line_spacing": first_layout_line.get("effective_line_spacing", line_spacing),
        "problem_preview": problem_preview if active_page_idx == 0 else None,
        "print_strokes": print_strokes,
        "image_stroke_range": [(len(problem_strokes) if active_page_idx == 0 else 0)+len(current_text_strokes),(len(problem_strokes) if active_page_idx == 0 else 0)+len(current_text_strokes)+len(image_strokes)],
        "text_stroke_offset": len(problem_strokes) if active_page_idx == 0 else 0,
        "editor_strokes": (problem_strokes if active_page_idx == 0 else []) + current_text_strokes + image_strokes + sketch_strokes + table_strokes + code_strokes,
        "object_previews": object_previews,
        "table_positions": table_engine.positions(table_pages.get(active_page_idx, ())),
        "table_stroke_offset": (len(problem_strokes) if active_page_idx == 0 else 0)+len(current_text_strokes)+len(image_strokes)+len(sketch_strokes),
        "total_pages": total_pages,
        "current_page": active_page_idx + 1,
        "stats": stats,
        "gcode_full": gcode_lines,
        "lines": current_page_lines
    }
    if (body.get('editor_wire') == 'sheet-v1' and body.get('editor_response') is True
            and text_layout_cache.converged(all_pages_strokes)
            and not problem_config.get("enabled") and not template_pages):
        result["spacing_converged"] = True
    neighbor = body.get("preview_neighbor")
    # Preload one nearby text-only page. It shares the already-computed
    # layout and deliberately contains no print commands.
    if (not first_ink and body.get("editor_response") is True and type(neighbor) is int
            and abs(neighbor - active_page_idx) == 1
            and 0 <= neighbor < len(all_pages_strokes)
            and not (neighbor == 0 and problem_config.get("enabled"))
            and not any(neighbor in pages for pages in objects)):
        neighbor_strokes = all_pages_strokes[neighbor]
        neighbor_lines = lines_by_page.get(neighbor, [])
        if sum(map(len, neighbor_strokes)) <= 150_000 and len(neighbor_lines) <= 160:
            result["neighbor_preview"] = {
                "current_page": neighbor + 1,
                "editor_strokes": neighbor_strokes,
                "lines": neighbor_lines,
                "image_stroke_range": [len(neighbor_strokes)] * 2,
                "stats": {"reference_anchor": stats['reference_anchor'] if grid_zero else text_reference_anchor(
                    neighbor_lines, m_left, layout_top + font_size, p_width, is_double_page)},
            }
    if body.get("editor_response") is not True:
        result["strokes"] = current_page_strokes
        if 'export_intervals' in body and not missing_glyphs:
            # Rebuild segments from the trusted, full compiled page. Keep page
            # coordinates and pressure tags, never accept raw storage commands.
            from resume_sheet import intervals_to_indices
            from stroke_motion import restore_tags, character_ranges
            ranges = body['export_intervals']
            if not isinstance(ranges,list) or not ranges or (skew and skew.active):
                raise ValueError('Проверьте диапазон штрихов и отключите калибровку листа.')
            selected = intervals_to_indices(ranges,0,len(print_strokes)-1,allow_inner=True)
            tags = restore_tags(stats.get('character_ranges',[]),len(print_strokes))
            selected_paths = [print_strokes[i] for i in selected]
            grouped = character_ranges([tags[i] for i in selected])
            _, lines, part = calculate_print_job(
                selected_paths, job_engine, feed_rate, travel_speed, pen_up_z, pen_down_z,
                prepared=True, physical=True, sheet_size=(print_width,print_height),
                sheet_origin=(origin_x,origin_y),motion=machine.get('motion'),range_tags=grouped)
            result.update(print_strokes=selected_paths,gcode_full=lines,
                          stats={**stats,**part,'character_ranges':grouped,'selection':True})
        # The library issues its own compile request on Save. Browsing pages
        # neither uses nor needs a serialized copy of a prepared print job.
        if export_only:
            return result
        if not missing_glyphs and "prepared_jobs" in globals():
            result["prepared_compile_id"] = prepared_jobs.remember(result, body)
    elif body.get('editor_wire') == 'sheet-v1':
        from editor_wire import sheet_response
        return sheet_response(result)
    return web.json_response(result)


async def api_render_formula(request: web.Request):
    body = await request.json()
    from formula_engine import FormulaLimit
    try:
        return _formula_response(body)
    except FormulaLimit as exc:
        return web.json_response(dict(success=False,error=str(exc),warnings=['limit']),status=400)
    except (ValueError,TypeError,OverflowError,RecursionError):
        return web.json_response(dict(success=False,error="Проверьте формулу и её размер."),status=400)


def _formula_response(body):
    if not isinstance(body,dict):raise ValueError()
    latex = body.get("latex") or body.get("unicode") or body.get("formula", "")
    if not isinstance(latex,str):raise ValueError()
    h = float(body.get("height", 12.0))
    stroke_w = float(body.get("stroke_width", 0.35))
    with_svg = bool(body.get("with_svg", True))
    font_id = body.get("font_id", "default")
    font = font_engine.get_font(font_id)
    font_glyphs = font.get("glyphs") if font else None
    cap_h = font.get("cap_height", 20.0) if font else 20.0

    from formula_engine import formula_engine, unicode_to_latex, latex_to_unicode, formula_warnings
    norm_latex = unicode_to_latex(latex)
    res = formula_engine.render_latex(
        norm_latex,
        target_height_mm=h,
        glyph_size_mm=float(body["glyph_size_mm"]) if body.get("glyph_size_mm") else None,
        font_glyphs=font_glyphs,
        cap_height=cap_h,
        stroke_width_mm=stroke_w
    )
    res['warnings']=formula_warnings(norm_latex)
    if not res.get("unicode_math"):
        res["unicode_math"] = latex_to_unicode(norm_latex)
    if with_svg and res.get("success"):
        if "svg" not in res or not res["svg"]:
            svg_info = formula_engine.render_svg(norm_latex)
            res["svg"] = svg_info.get("svg", "")
    return web.json_response(res)


async def api_formula_convert(request: web.Request):
    body = await request.json()
    from formula_engine import FormulaLimit
    if not isinstance(body,dict) or not isinstance(body.get('text',''),str):
        return web.json_response(dict(success=False,error="Проверьте текст формулы."),status=400)
    try:
        return _formula_conversion(body)
    except FormulaLimit as exc:
        return web.json_response(dict(success=False,error=str(exc),warnings=['limit']),status=400)


def _formula_conversion(body):
    raw = body.get("text", "")
    direction = body.get("direction", "to_latex")
    from formula_engine import unicode_to_latex, latex_to_unicode
    if direction == "to_latex":
        converted = unicode_to_latex(raw)
    else:
        converted = latex_to_unicode(raw)
    return web.json_response({
        "success": True,
        "input": raw,
        "output": converted,
        "unicode": latex_to_unicode(converted) if direction == "to_latex" else converted,
        "latex": converted if direction == "to_latex" else unicode_to_latex(converted)
    })


async def api_formula_presets(request: web.Request):
    from formula_engine import formula_engine
    return web.json_response(formula_engine.presets)


async def api_render_graph(request: web.Request):
    body = await request.json()
    expr = body.get("expr", "sin(x)")
    x_min = float(body.get("x_min", -5.0))
    x_max = float(body.get("x_max", 5.0))
    y_min_raw = body.get("y_min")
    y_max_raw = body.get("y_max")
    y_min = float(y_min_raw) if y_min_raw is not None and str(y_min_raw).strip() != "" else None
    y_max = float(y_max_raw) if y_max_raw is not None and str(y_max_raw).strip() != "" else None
    w = float(body.get("width_mm", 60.0))
    h = float(body.get("height_mm", 45.0))
    show_axes = bool(body.get("show_axes", True))
    show_grid = bool(body.get("show_ticks", body.get("show_grid", False)))
    show_arrows = bool(body.get("show_arrows", True))
    show_labels = bool(body.get("show_labels", True))
    font_id = body.get("font_id", "default")
    font = font_engine.get_font(font_id)
    font_glyphs = font.get("glyphs") if font else None

    from graph_engine import graph_engine
    res = graph_engine.render_graph(
        expr=expr,
        x_min=x_min,
        x_max=x_max,
        y_min=y_min,
        y_max=y_max,
        width_mm=w,
        height_mm=h,
        show_axes=show_axes,
        show_grid=show_grid,
        show_arrows=show_arrows,
        show_labels=show_labels,
        font_glyphs=font_glyphs
    )
    return web.json_response(res)


async def api_render_table(request: web.Request):
    body = await request.json()
    cols = int(body.get("cols", 3))
    rows = int(body.get("rows", 3))
    col_w = body.get("col_widths_mm")
    row_h = float(body.get("row_height_mm", 10.0))
    cells = body.get("cells_data", [])
    font_id = body.get("font_id", "default")
    font = font_engine.get_font(font_id)
    active_glyphs = font.get("glyphs") if font else None
    cap_h = font.get("cap_height", 20.0) if font else 20.0
    thdr = bool(body.get("header_row", True))

    from table_engine import table_engine
    res = table_engine.render_table(
        cols=cols,
        rows=rows,
        col_widths_mm=col_w,
        row_height_mm=row_h,
        x_mm=0.0,
        y_mm=0.0,
        cells_data=cells,
        font_glyphs=active_glyphs,
        cap_height=cap_h,
        header_row=thdr
    )
    return web.json_response(res)


async def api_render_code(request: web.Request):
    body = await request.json()
    code_text = body.get("code_text", "")
    lang = body.get("lang", "python")
    font_id = body.get("font_id", "default")
    font = font_engine.get_font(font_id)
    active_glyphs = font.get("glyphs") if font else None
    cap_h = font.get("cap_height", 20.0) if font else 20.0
    cborder = bool(body.get("show_border", True))
    clinenums = bool(body.get("show_line_numbers", True))
    cfont_size = float(body.get("font_size_mm", 5.5))
    cline_spacing = float(body.get("line_spacing_mm", 7.5))

    from code_engine import code_engine
    res = code_engine.render_code_block(
        code_text=code_text,
        lang=lang,
        x_mm=0.0,
        y_mm=0.0,
        font_glyphs=active_glyphs,
        cap_height=cap_h,
        font_size_mm=cfont_size,
        line_spacing_mm=cline_spacing,
        show_border=cborder,
        show_line_numbers=clinenums
    )
    return web.json_response(res)


async def api_graph_presets(request: web.Request):
    from graph_engine import graph_engine
    return web.json_response(graph_engine.presets)


AUTOSAVE_FILE = os.path.join(BASE_DIR, "autosave_project.json")
PREFERENCES_FILE = os.path.join(os.path.dirname(AUTOSAVE_FILE), "appearance.json")

async def api_appearance(request):
    defaults = {"accent": "#0f6cbd", "ink": "#1e3a8a", "interface": "material"}
    colors = ("accent", "ink")
    if os.path.exists(PREFERENCES_FILE):
        try:
            with open(PREFERENCES_FILE, encoding='utf-8') as f:
                saved = json.load(f)
            defaults.update({k: saved[k] for k in colors if re.fullmatch(r'#[0-9a-fA-F]{6}', str(saved.get(k, '')))})
            if saved.get('interface') in ('material', 'classic'):
                defaults['interface'] = saved['interface']
        except (ValueError, AttributeError, TypeError):
            pass
    if request.method == 'POST':
        data = await request.json()
        if not isinstance(data, dict) or any(not re.fullmatch(r'#[0-9a-fA-F]{6}', str(data.get(k, ''))) for k in colors):
            return web.json_response({"error": "Выберите корректные цвета"}, status=400)
        if data.get('interface', defaults['interface']) not in ('material', 'classic'):
            return web.json_response({"error": "Выберите доступный интерфейс"}, status=400)
        defaults.update({k: data[k] for k in colors})
        defaults['interface'] = data.get('interface', defaults['interface'])
        temp = PREFERENCES_FILE + '.tmp'
        with open(temp, 'w', encoding='utf-8') as f:
            json.dump(defaults, f)
        os.replace(temp, PREFERENCES_FILE)
    return web.json_response(defaults)

async def api_measure_problem(request):
    from problem_layout import render_problem_layout
    body=await request.json();page=body.get('page',{});text=body.get('text',{})
    try:
        _,_,preview=render_problem_layout(body.get('problem_layout'),font_engine,text.get('font_id','font_01'),
            float(text.get('size',8)),float(text.get('line_spacing',12)),float(page.get('width',210)),float(page.get('height',297)),
            float(page.get('margin_left',20)),float(page.get('margin_top',20)),float(page.get('margin_right',20)),float(page.get('margin_bottom',20)),
            page.get('preset')=='NOTEBOOK_DOUBLE' or bool(page.get('is_double_page',False)),body.get('realism',{}),body.get('text',{}).get('humanize',{}))
        return web.json_response({'success':True,'problem_preview':preview})
    except (ValueError,TypeError) as e:
        return web.json_response({'success':False,'error':str(e)},status=400)


async def api_normalize_problem(request):
    from problem_fields import normalize_fields
    data=await request.json()
    given,find=normalize_fields(data.get('given',''),data.get('find',''))
    return web.json_response({'given':'\n'.join(given),'find':', '.join(find)})


async def api_editor_preferences(request):
    path = os.path.join(os.path.dirname(AUTOSAVE_FILE), 'editor_preferences.json')
    saved = {}
    if os.path.exists(path):
        try:
            with open(path, encoding='utf-8') as f:
                saved = json.load(f)
            if not isinstance(saved, dict): saved = {}
        except (ValueError, OSError):
            saved = {}
    if request.method == 'POST':
        data = await request.json()
        try:
            size = float(data.get('font_size', 8))
            if not 4 <= size <= 22 or not font_engine.get_font(data.get('font_id', '')):
                raise ValueError()
        except (TypeError, ValueError, AttributeError):
            return web.json_response({'error': 'Выберите доступный почерк и размер от 4 до 22 мм'}, status=400)
        saved = {'font_id': data['font_id'], 'font_size': size}
        with open(path + '.tmp', 'w', encoding='utf-8') as f:
            json.dump(saved, f, ensure_ascii=False)
        os.replace(path + '.tmp', path)
    return web.json_response(saved)


PROJECT_SAVE_LOCK=threading.RLock()

def save_project_state(data):
    if not isinstance(data,dict):raise ValueError('Некорректный проект')
    with PROJECT_SAVE_LOCK:
        if os.path.exists(AUTOSAVE_FILE):
            try:
                with open(AUTOSAVE_FILE,encoding='utf-8') as f:old=json.load(f)
                if float(old.get('timestamp',0))>float(data.get('timestamp',0)):return False
            except (ValueError,TypeError,OSError):pass
        folder=os.path.dirname(os.path.abspath(AUTOSAVE_FILE));os.makedirs(folder,exist_ok=True)
        name=None
        try:
            with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',dir=folder,prefix='project-',suffix='.tmp',delete=False) as f:
                name=f.name;json.dump(data,f,ensure_ascii=False);f.flush();os.fsync(f.fileno())
            os.replace(name,AUTOSAVE_FILE)
        finally:
            if name and os.path.exists(name):os.unlink(name)
    return True

async def api_project_autosave_post(request: web.Request):
    try:
        data=await request.json()
        written=await asyncio.to_thread(save_project_state,data)
        return web.json_response({'success':True,'saved_at':time.time(),'written':written})
    except Exception as e:
        return web.json_response({'success':False,'error':str(e)},status=500)


async def api_project_autosave_get(request: web.Request):
    try:
        if os.path.exists(AUTOSAVE_FILE):
            with open(AUTOSAVE_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            return web.json_response({"success": True, "project": data})
        return web.json_response({"success": False, "error": "No autosave found"})
    except Exception as e:
        return web.json_response({"success": False, "error": str(e)}, status=500)



def extract_docx(file_bytes: bytes, *, with_count=False, tables=None, formatting=None) -> tuple:
    extracted_images = []
    paragraphs = []
    with zipfile.ZipFile(io.BytesIO(file_bytes)) as z:
        parts = z.infolist()
        if len({item.filename for item in parts}) != len(parts):
            raise ValueError('Повторяющиеся компоненты в документе Word. Сохраните файл заново.')
        if (len(parts) > 10000 or sum(item.file_size for item in parts) > 192 * 1024 * 1024
                or any(item.file_size > MAX_DOCX_XML for item in parts if item.filename == 'word/document.xml')):
            raise ValueError('Слишком большой документ Word. Разделите его на части.')
        if 'word/document.xml' not in z.namelist():
            raise ValueError('В файле нет основного документа Word.')
        _check_image_size(sum(item.file_size for item in parts if item.filename.startswith('word/media/')))
        for item in parts:
            fname = item.filename
            if not item.is_dir() and fname.startswith("word/media/"):
                try:
                    img_data = z.read(item)
                    base_name = os.path.basename(fname)
                    ext = base_name.lower().split('.')[-1]
                    mime = 'image/jpeg' if ext == 'jpg' else f"image/{ext}" if ext in ("png", "jpeg", "gif", "webp", "bmp") else "image/png"
                    b64 = base64.b64encode(img_data).decode("ascii")
                    extracted_images.append({
                        "name": base_name,
                        "base64": f"data:{mime};base64,{b64}",
                        "width": 55.0,
                        "height": 45.0
                    })
                except Exception as err:
                    print(f"[extract_docx] Image extraction error: {err}")

        if 'word/document.xml' in z.namelist():
            xml_data = z.read('word/document.xml')
            if formatting is not None and b'<!DOCTYPE' in xml_data.replace(b'\x00',b'').upper():
                raise ValueError('Объявления DTD в файле Word не поддерживаются.')
            tree = ET.fromstring(xml_data)
            import picture_spaces
            extracted_images = picture_spaces.word_images(z,tree,extracted_images)
            ns = {'w': 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
            from table_studio import word_tables
            skip = word_tables(tree, tables) if tables is not None else set()
            if formatting is not None:
                from word_flow import read
                text,styles = read(z,tree,tables or [],extracted_images,skip)
                formatting['paragraph_styles'] = styles
                result = text, extracted_images
                if with_count:
                    return (*result, len(tree.findall('.//{http://schemas.openxmlformats.org/officeDocument/2006/math}oMath')))
                return result
            for p in tree.iterfind('.//w:p', ns):
                if p in skip:
                    continue
                from word_math import paragraph_with_math
                paragraphs.append(paragraph_with_math(p))

    res = []
    for p in paragraphs:
        if p or (res and res[-1]):
            res.append(p)
    if extracted_images:
        picture_spaces.set_offsets(tree, extracted_images, paragraphs, skip)
    result = ('\n\n'.join(res).strip(), extracted_images)
    if with_count:
        return (*result, len(tree.findall('.//{http://schemas.openxmlformats.org/officeDocument/2006/math}oMath')))
    return result


def extract_pdf(file_bytes: bytes) -> tuple:
    if not pypdf or not file_bytes:
        return "", []
    try:
        reader = pypdf.PdfReader(io.BytesIO(file_bytes))
    except Exception as e:
        print(f"[extract_pdf] Error reading PDF bytes: {e}")
        return "", []

    pages_text = []
    extracted_images = []
    image_total = 0
    for p_idx, page in enumerate(reader.pages):
        try:
            t = page.extract_text()
            if t:
                pages_text.append(t.strip())
        except Exception:
            pass

        try:
            for img_idx, img_obj in enumerate(page.images):
                img_data = img_obj.data
                image_total += len(img_data)
                _check_image_size(image_total)
                img_name = img_obj.name or f"pdf_img_p{p_idx+1}_{img_idx+1}.png"
                ext = img_name.lower().split('.')[-1]
                mime = 'image/jpeg' if ext == 'jpg' else f"image/{ext}" if ext in ("png", "jpeg", "gif", "webp", "bmp") else "image/png"
                b64 = base64.b64encode(img_data).decode("ascii")
                extracted_images.append({
                    "name": img_name,
                    "data": b64,
                    "ext": ext,
                    "base64": f"data:{mime};base64,{b64}",
                    "width": 55.0,
                    "height": 45.0
                })
        except DocumentImageLimit:
            raise
        except Exception as err:
            print(f"[extract_pdf] Image extraction error on page {p_idx+1}: {err}")

    return '\n\n'.join(pages_text).strip(), extracted_images


async def api_upload_document(request: web.Request):
    reader = await request.multipart()
    field = await reader.next()
    if not field or not field.filename:
        return web.json_response({"success": False, "error": "No file uploaded"}, status=400)
        
    filename = field.filename.lower()
    content_bytes = bytearray()
    while True:
        chunk = await field.read_chunk(65536)
        if not chunk:
            break
        if len(content_bytes) + len(chunk) > MAX_UPLOAD:
            return web.json_response({'success': False, 'error': 'Размер файла превышает 64 МБ.'}, status=413)
        content_bytes.extend(chunk)
    
    extracted_text = ""
    extracted_images = []
    formula_count = 0
    tables = []
    formatting = {}
    try:
        if filename.endswith(".docx"):
            extracted_text, extracted_images, formula_count = await asyncio.to_thread(
                extract_docx, content_bytes, with_count=True, tables=tables,
                formatting=formatting if getattr(request, 'query', {}).get('word_styles') == '1' else None)
        elif filename.endswith(".pdf"):
            extracted_text, extracted_images = await asyncio.to_thread(extract_pdf, content_bytes)
        elif filename.endswith((".txt",".md",".markdown")):
            for enc in ("utf-8-sig", "cp1251", "latin1"):
                try:
                    extracted_text = content_bytes.decode(enc)
                    break
                except Exception:
                    continue
        else:
            extracted_text = content_bytes.decode("utf-8", errors="replace")
    except Exception as e:
        return web.json_response({"success": False, "error": f"Не удалось прочитать документ. {e}"}, status=400)
        
    if not extracted_text and not extracted_images and not tables:
        return web.json_response({"success": False, "error": "Файл пуст или текст/картинки не удалось извлечь"}, status=400)
        
    return web.json_response({
        "success": True,
        "filename": field.filename,
        "text": extracted_text,
        "formula_count": formula_count,
        **formatting,
        "tables": tables,
        "char_count": len(extracted_text),
        "word_count": len(extracted_text.split()),
        "images": extracted_images
    })


async def api_compile_print_range(request: web.Request):
    """Generate G-code for already prepared strokes selected in the print preview."""
    try:
        body = await request.json()
        machine = body['machine']
        strokes = body['strokes']
        settings = {name: float(machine[name]) for name in
                    ('feed_rate', 'travel_speed', 'pen_up_z', 'pen_down_z')}
        if not isinstance(strokes, list) or not strokes or not any(strokes):
            raise ValueError('Выберите штрихи для печати.')
        cal = globals().get('paper_skew')
        active = cal and cal.active
        if body.get('revision') != (cal.revision if active else None):
            raise ValueError('Калибровка изменилась. Пересчитайте лист перед печатью.')
        if active and cal.surface and body.get('shifted'):
            raise ValueError('При переносе нуля на штрих сначала отключите карту высот.')
        size = body.get('size',[0,0])
        origin = body.get('origin',[0,0])
        if active and cal.surface and any(not isinstance(p,list) or len(p)!=2 or not all(math.isfinite(x) for x in p) for p in (size, origin)):
            raise ValueError('Проверьте размер и начало листа.')
        job_engine = copy(gcode_engine)
        job_engine.pen_speed = float(machine.get('pen_speed', job_engine.pen_speed))
        _, gcode, _ = calculate_print_job(strokes, job_engine, **settings, prepared=True,
                                          calibration=cal, physical=True, sheet_size=size, sheet_origin=origin,
                                          motion=machine.get('motion'), range_tags=body.get('characters',[]))
    except (ValueError, KeyError, TypeError, OverflowError) as exc:
        return web.json_response({'success': False, 'error': str(exc)}, status=400)
    return web.json_response({'success': True, 'gcode': gcode})


async def api_start_print(request: web.Request):
    import print_preflight
    body = await _machine_body(request)
    if _connection_lock.locked() or serial_engine.releasing:
        return web.json_response({'success': False, 'error': 'Дождитесь завершения команды плоттера.'}, status=409)
    page_number = body.get('page', 0)
    commands = body.get('gcode', [])
    if (type(page_number) is not int or page_number < 0
            or not isinstance(commands, list)
            or any(not isinstance(cmd, str) or '\n' in cmd or '\r' in cmd for cmd in commands)
            or not isinstance(body.get('paper_sample_id', ''), str)):
        return _machine_error('Проверьте номер листа и формат команд печати.', 400)
    alignment = body.get('alignment_test') is True
    rehearsal=body.get('test_pass')
    if 'test_pass' in body and (rehearsal not in ('frame','travel') or body.get('confirmed') is not True
            or alignment or body.get('paper_sample_id') or body.get('prepared_job_id') or 'sheet' not in body):
        return _machine_error('Для пробы сначала проверьте лист и подтвердите движение.',400)
    saved = None
    if body.get('prepared_job_id'):
        try:saved=prepared_jobs.get(body['prepared_job_id'])
        except (ValueError,TypeError,OSError) as exc:return web.json_response({'success':False,'error':str(exc)},status=409)
        if alignment or body.get('partial') or body.get('paper_sample_id') or 'paper_gcode' in request or paper_skew.active:
            return web.json_response({'success':False,'error':'Готовое задание печатается целиком, без перекоса и привязки к углам.'},status=409)
    sample = None
    if body.get('paper_sample_id'):
        sample = globals().get('paper_samples', {}).get(body['paper_sample_id'])
        if not sample or time.monotonic()-sample['created']>600:
            return web.json_response({'success':False,'error':'Предпросмотр пробы устарел. Обновите пробу.'},status=409)
        if alignment:
            return web.json_response({'success':False,'error':'Выберите один вид пробы.'},status=400)
    recover = body.get('new_origin') is True or sample is not None or saved is not None
    partial = bool(body.get('partial'))
    gcode_lines = request.get('paper_gcode', body.get("gcode", []))
    if sample is not None:gcode_lines=sample['gcode']
    if saved is not None:gcode_lines=saved['snapshot']['gcode_full']
    if alignment:
        from print_origin import alignment_gcode
        try:gcode_lines=alignment_gcode(serial_engine, paper_skew if paper_skew.active else None)
        except ValueError as exc:return web.json_response({'success':False,'error':str(exc)},status=400)
    if not gcode_lines:
        return web.json_response({"success": False, "error": "No G-code provided"}, status=400)
    if serial_engine.is_streaming:return web.json_response({'success':False,'error':'Печать уже выполняется'},status=409)
    cancelled = job_session.phase == 'cancelled'
    if cancelled and not (recover or alignment):
        return web.json_response({'success':False,'error':'Задание отменено. Начните новую печать от текущего положения ручки.'},status=409)
    if (recover or alignment) and 'paper_gcode' in request:
        return web.json_response({'success':False,'error':'Для новой точки начала отключите привязку к углам листа.'},status=409)
    if recover and not cancelled and not alignment and sample is None and saved is None:
        return web.json_response({'success':False,'error':'Новая точка доступна после отмены задания.'},status=409)
    if body.get('print_session')!=job_session.token():
        return _machine_error('Запрос печати устарел. Повторите запуск.')
    from plot_guard import validate
    up,down=serial_engine.pen_up_z,serial_engine.pen_down_z
    limits=getattr(serial_engine,'travel_limits',None)
    target=serial_engine.serial_port
    revision=serial_engine.coordinate_revision
    same_bounds=request.get('paper_bounds_unchanged',lambda:True)
    network=getattr(serial_engine,'network_transport',False)
    sheet=body.get('sheet')
    if saved is not None:
        sheet=print_preflight.page_from_stats(saved['snapshot']['stats'])
    params=print_preflight.profile(serial_engine)
    try:
        print_preflight.require_current_limits(serial_engine)
        if rehearsal:
            if globals().get('disable_physical',False) and not serial_engine.virtual:raise ValueError('В проверочном режиме движение отключено.')
            preflight_tickets.consume(body.get('ticket'),
                print_preflight.stamp(gcode_lines,sheet,body.get('print_session'),serial_engine,paper_skew))
        if sheet is not None or rehearsal:
            _,gcode_lines=await asyncio.to_thread(print_preflight.inspect,gcode_lines,sheet,paper_skew,
                request.get('paper_frame'),params,rehearsal or 'check')
        else:
            await asyncio.to_thread(validate,gcode_lines,up,down,network=network,limits=limits)
    except (ValueError,TypeError,OverflowError) as exc:
        return _machine_error(str(exc),400)
    if (_connection_lock.locked() or serial_engine.serial_port is not target
            or serial_engine.coordinate_revision!=revision or not same_bounds()
            or serial_engine.is_streaming or serial_engine.releasing
            or serial_engine.travel_stale or params!=print_preflight.profile(serial_engine)
            or getattr(serial_engine,'travel_limits',None)!=limits):
        return _machine_error('Устройство или настройки изменились. Проверьте задание.')
    recover = recover or alignment
    if recover and not serial_engine.is_connected:
        return web.json_response({'success':False,'error':'Сначала подключите плоттер'},status=409)
    generation = serial_engine.stop_generation
    if not recover and not network:
        from print_origin import verify_idle
        try:
            verified_revision=await asyncio.to_thread(verify_idle,serial_engine,generation)
        except (ValueError,OSError) as exc:
            return _machine_error(str(exc))
        if (serial_engine.serial_port is not target or verified_revision!=revision
                or generation!=serial_engine.stop_generation or _connection_lock.locked()
                or serial_engine.travel_stale or params!=print_preflight.profile(serial_engine) or not same_bounds()):
            return _machine_error('Устройство или настройки изменились. Проверьте задание.')
    if not job_session.begin(body.get('print_session')):
        return web.json_response({'success':False,'error':'Запрос печати устарел или отменён. Нажмите «Начать печать» заново.'},status=409)
    active_token=job_session.token()
    if recover or network:
        token = job_session.token()
        port = serial_engine.serial_port
        from print_origin import prepare
        try:
            verified_revision=await asyncio.to_thread(prepare, serial_engine, generation, unlock_alarm=cancelled)
            print_preflight.require_current_limits(serial_engine)
            if serial_engine.travel_limits!=limits:
                # The origin was deliberately changed. Recheck the whole path
                # inside the translated rectangle before sending any motion.
                await asyncio.to_thread(validate,gcode_lines,up,down,network=network,limits=serial_engine.travel_limits)
        except (ValueError, OSError) as exc:
            if job_session.valid(token):job_session.cancel()
            return web.json_response({'success':False,'error':str(exc)},status=409)
        if (not job_session.valid(token) or generation != serial_engine.stop_generation or serial_engine.serial_port is not port
                or not same_bounds() or serial_engine.coordinate_revision != verified_revision
                or ((network or paper_skew.active) and revision != verified_revision)):
            if job_session.valid(token):job_session.cancel()
            return web.json_response({'success':False,'error':'Подготовка отменена'},status=409)
    # Preparation awaits serial acknowledgements: recheck calibration before motion.
    try:paper_skew.validate_start(dict(body,gcode=gcode_lines), 'paper_gcode' in request)
    except ValueError as exc:
        job_session.cancel()
        return web.json_response({'success':False,'error':str(exc)},status=409)
    project=None if rehearsal or serial_engine.virtual else body.get('project')
    serial_engine.relative_job = 'prepared-job' if saved is not None else 'paper-sample' if sample is not None else 'alignment' if alignment else 'section' if recover and partial else None
    if 'print_timing' in globals():
        if alignment or rehearsal or serial_engine.virtual or sample is not None or saved is not None:print_timing.active=None
        else:print_timing.begin(commands,project,page_number,partial,serial_engine)
    try:journal_run=None if serial_engine.virtual else prepared_jobs.begin(saved['name'] if saved else 'Прогон без чернил' if rehearsal else 'Проба' if alignment or sample is not None else 'Документ', saved['id'] if saved else None)
    except (OSError,ValueError):journal_run=None  # Journal must not block regular printing.
    if serial_engine.virtual and sheet is not None:
        # Record the same inverse transform used by preflight, before the
        # stream thread can advance. Layout metadata never drives the port.
        with serial_engine._lock:
            projection=print_preflight.Footprint(sheet,paper_skew,request.get('paper_frame'))
            serial_engine.serial_port.paper.set_paper(body.get('simulation_paper'),projection,page_number,down)
    ok = serial_engine.start_stream(gcode_lines, preview_bounds_frame=request.get('paper_frame'))
    request['print_started'] = ok
    if ok and not alignment and sample is None and saved is None and isinstance(project, dict):
        queue_print_snapshot(project, body.get('snapshot_thumbnail', ''))
    if not ok and journal_run:
        try:prepared_jobs.finish('failed',journal_run)
        except (OSError,ValueError):pass
    if not ok and 'print_timing' in globals():print_timing.active=None
    if not ok:job_session.cancel()
    return web.json_response({'success':ok,'error':serial_engine.last_error if not ok else '', 'print_session':active_token if ok else job_session.token()})


async def api_pause_print(request: web.Request):
    try:body=await request.json()
    except Exception:body={}
    if not job_session.valid(body.get('print_session')):return web.json_response({'success':False,'error':'Задание отменено или изменилось'},status=409)
    after_lift = body.get('after_lift') is True
    ok=serial_engine.pause_after_lift() if after_lift else serial_engine.pause_stream()
    error = 'До конца задания нет следующего полного подъёма. Доступна обычная пауза.' if after_lift and not ok else ''
    return web.json_response({"success":bool(ok),"status":serial_engine.get_status(),"error":error})


async def api_resume_print(request: web.Request):
    try:body=await request.json()
    except Exception:body={}
    if not job_session.valid(body.get('print_session')):return web.json_response({'success':False,'error':'Задание отменено или изменилось'},status=409)
    resumed=serial_engine.resume_stream()
    return web.json_response({"success":bool(resumed),"status":serial_engine.get_status()})


async def api_finish_lift(request: web.Request):
    body=await request.json()
    if not isinstance(body,dict) or not job_session.valid(body.get('print_session')):
        return web.json_response({'success':False,'error':'Задание отменено или изменилось'},status=409)
    if not serial_engine.finish_at_lift():
        return web.json_response({'success':False,'error':'Нужна пауза после подтверждённого подъёма пера.'},status=409)
    # No queued data remains in the board. Ask for a new origin next time,
    # without scheduling a controller reset, a return move or the next sheet.
    if globals().get('print_timing'):print_timing.active=None
    job_session.cancel()
    return web.json_response({'success':True,'status':serial_engine.get_status()})


async def api_stop_print(request: web.Request):
    if globals().get('usb_recovery'):usb_recovery.stop()
    if getattr(globals().get('plot_bridge'), 'active', False):
        plot_bridge.stop()
        return web.json_response({'success':True,'released':False,'release_error':'Принят запрос остановки моста.'})
    if getattr(globals().get('device_driver'), 'active', False):
        device_driver.cancel()
        return web.json_response({'success':True,'released':False,'release_error':'Передана команда остановки. Проверьте устройство.'})
    sent=serial_engine.stop_stream()
    generation = serial_engine.stop_generation
    if 'print_timing' in globals():print_timing.active=None
    if not serial_engine.is_connected:
        return web.json_response({'success':True,'released':False})
    if not sent:
        return web.json_response({'success':False,'error':'Не удалось передать сброс контроллеру.'},status=503)
    if getattr(serial_engine,'network_transport',False):
        target=serial_engine.serial_port
        serial_engine.releasing=True
        try:
            async with _connection_lock:
                if serial_engine.serial_port is target:
                    await asyncio.to_thread(serial_engine.disconnect)
        finally:
            serial_engine.releasing=False
        return web.json_response({'success':True,'released':False,'release_error':
            'Запрос остановки передан. Сеть отключена. Проверьте плоттер и установите рабочий ноль перед новым подключением.'})
    from print_origin import release_motors
    serial_engine.releasing = True
    try:
        await asyncio.to_thread(release_motors, serial_engine, generation)
        if generation != serial_engine.stop_generation:
            raise ValueError('Операция отменена повторным стопом.')
        try:
            job_session.remember_release(generation)
        except OSError as exc:
            serial_engine.log(f'Не удалось сохранить состояние остановки: {exc}', 'warning')
    except (ValueError,OSError) as exc:
        return web.json_response({'success':True,'released':False,'release_error':str(exc)})
    finally:
        if generation == serial_engine.stop_generation:
            serial_engine.releasing = False
    response={'success':True,'released':True}
    # Only the simulator knows contact. Never infer physical pressure from Z.
    if getattr(serial_engine,'virtual',False):
        with serial_engine._lock:
            paper=getattr(serial_engine.serial_port,'paper',None)
            if paper is not None:
                response['sim_pen_contact']=(paper.work[2]-paper.contact)*(paper.contact-paper.up)>=0
    return web.json_response(response)


async def index(request: web.Request):
    # Native WebView uses a new port on every launch. Seed the selected language
    # before the editor creates its first example. Browser sessions use localStorage.
    language = globals().get('desktop_language')
    if language:
        code = language()
        if code in ('ru', 'en'):
            with open(os.path.join(STATIC_DIR, 'index.html'), encoding='utf-8') as file:
                page = file.read().replace('<html lang="ru">', f'<html lang="{code}" data-interface-language="{code}">', 1)
            return web.Response(text=page, content_type='text/html', headers={'Cache-Control': 'no-store'})
    return web.FileResponse(os.path.join(STATIC_DIR, "index.html"))


async def api_command(request: web.Request):
    body = await _machine_body(request)
    return await _manual_command(body.get("cmd"), body)


@web.middleware
async def no_cache_middleware(request: web.Request, handler):
    # The desktop UI is served on a loopback port. No external page needs to
    # call this API, open its WebSocket or embed it in an iframe.
    hosts = request.headers.getall('Host', [])
    origins = request.headers.getall('Origin', [])
    if (len(hosts) != 1
            or not re.fullmatch(r'(?:127\.0\.0\.1|localhost|\[::1\])(?::[0-9]{1,5})?', hosts[0], re.I)
            or (origins and origins != [f'{request.scheme}://{hosts[0]}'])
            or request.headers.get('Sec-Fetch-Site', 'none') not in ('same-origin', 'none')):
        return web.json_response({'success': False, 'error': 'Недопустимый источник запроса.'}, status=403)
    try:
        response = await handler(request)
    except web.HTTPRequestEntityTooLarge:
        response = web.json_response({"success": False, "error": "Задание превышает 64 МБ. Разделите его на несколько страниц."}, status=413)
    response.headers['Cache-Control'] = 'no-cache, no-store, must-revalidate, max-age=0'
    response.headers['Pragma'] = 'no-cache'
    response.headers['Expires'] = '0'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['X-Frame-Options'] = 'SAMEORIGIN'
    response.headers['Content-Security-Policy'] = (
        "frame-ancestors 'self'; base-uri 'self'; object-src 'none'; "
        "img-src 'self' data: blob:; frame-src 'self'; form-action 'self'; font-src 'self' data:"
    )
    response.headers['Referrer-Policy'] = 'no-referrer'
    return response


def make_app():
    app = web.Application(middlewares=[no_cache_middleware], client_max_size=MAX_UPLOAD)
    import print_session
    global job_session
    job_session = print_session.install(app,sys.modules[__name__])
    import prepared_jobs as prepared_jobs_module
    global prepared_jobs
    prepared_jobs = prepared_jobs_module.install(app,sys.modules[__name__])
    from pathlib import Path
    import work_templates, user_backup
    work_templates.register_routes(app,Path(AUTOSAVE_FILE).parent)
    user_backup.register_routes(app,Path(AUTOSAVE_FILE).parent,USER_FONTS_DIR)
    import ai_assistant
    ai_assistant.install(app,sys.modules[__name__])
    import document_tools
    document_tools.install(app,sys.modules[__name__])
    import studio_settings
    studio_settings.install(app,sys.modules[__name__])
    import settings_transfer
    settings_transfer.install(app,sys.modules[__name__])
    import grbl_export
    grbl_export.install(app,sys.modules[__name__])
    import cell_letters
    cell_letters.install(app,sys.modules[__name__])
    import font_catalog
    font_catalog.install(app,sys.modules[__name__])
    import font_interchange
    font_interchange.install(app,sys.modules[__name__])
    import word_draft
    word_draft.install(app,sys.modules[__name__])
    import notes_library
    notes_library.install(app,sys.modules[__name__])
    import portable_note
    portable_note.install(app,sys.modules[__name__])
    import proofreading
    proofreading.install(app)
    import resume_sheet
    resume_sheet.install(app, sys.modules[__name__])
    import paper_profiles, handwriting_check, paper_sample, font_fit
    for module in (paper_profiles, handwriting_check, paper_sample, font_fit):
        module.install(app,sys.modules[__name__])
    import image_labels
    image_labels.install(app,sys.modules[__name__])
    import text_editor_service
    text_editor_service.install(app,sys.modules[__name__])
    import font_library
    font_library.install(app, sys.modules[__name__])
    import paper_bounds
    paper_bounds.install(app, sys.modules[__name__])
    import print_preflight
    global preflight_tickets
    preflight_tickets=print_preflight.install(app,sys.modules[__name__])
    import virtual_plotter
    virtual_plotter.install(app,sys.modules[__name__])
    import axis_check
    axis_check.install(app,sys.modules[__name__])
    import esp_storage
    esp_storage.install(app,sys.modules[__name__])
    import paper_skew
    import pen_trials
    pen_trials.install(app, sys.modules[__name__])
    import pen_monitor
    pen_monitor.install(app, sys.modules[__name__])
    import device_sender
    import device_profiles
    device_profiles.install_presets(app,sys.modules[__name__])
    global device_driver
    device_driver = device_sender.install(app, sys.modules[__name__])
    import network_plotter
    global plot_bridge
    plot_bridge = network_plotter.install(app, sys.modules[__name__])
    import controller_studio
    global usb_recovery
    usb_recovery = controller_studio.install(app, sys.modules[__name__])
    import technical_letters
    technical_letters.install(app)
    import sheet_export
    sheet_export.install(app, sys.modules[__name__])
    import picture_spaces
    picture_spaces.install(app,sys.modules[__name__])
    import sheet_link
    sheet_link.install(app, sys.modules[__name__])
    import vector_studio
    vector_studio.install(app, sys.modules[__name__])
    import photo_studio
    photo_studio.install(app, sys.modules[__name__])
    import table_studio
    table_studio.install(app, sys.modules[__name__])
    paper_skew.install(app, sys.modules[__name__])
    app.router.add_get('/ws', handle_ws)
    app.router.add_get('/api/ports', api_ports)
    app.router.add_post('/api/connect', api_connect)
    app.router.add_post('/api/disconnect', api_disconnect)
    app.router.add_get('/api/status', api_status)
    app.router.add_post('/api/problem/measure', api_measure_problem)
    app.router.add_post('/api/problem/normalize', api_normalize_problem)
    app.router.add_get('/api/editor-preferences', api_editor_preferences)
    app.router.add_post('/api/editor-preferences', api_editor_preferences)
    app.router.add_get('/api/appearance', api_appearance)
    app.router.add_post('/api/appearance', api_appearance)
    app.router.add_post('/api/command', api_command)
    app.router.add_post('/api/jog', api_jog)
    app.router.add_post('/api/pen', api_pen)
    app.router.add_post('/api/zero', api_zero)
    app.router.add_post('/api/return-zero', api_return_zero)
    app.router.add_post('/api/unlock', api_unlock)
    app.router.add_post('/api/reset', api_soft_reset)
    app.router.add_get('/api/fonts', api_fonts)
    app.router.add_get('/api/fonts/{font_id}', api_get_font)
    app.router.add_post('/api/fonts/save', api_save_font)
    app.router.add_post('/api/compile-document', api_compile_document)
    app.router.add_post('/api/render-formula', api_render_formula)
    app.router.add_get('/api/formula-presets', api_formula_presets)
    app.router.add_post('/api/formula/convert', api_formula_convert)
    app.router.add_post('/api/render-graph', api_render_graph)
    app.router.add_get('/api/graph-presets', api_graph_presets)
    app.router.add_post('/api/render-table', api_render_table)
    app.router.add_post('/api/render-code', api_render_code)
    app.router.add_post('/api/project/autosave', api_project_autosave_post)
    app.router.add_get('/api/project/autosave', api_project_autosave_get)
    app.router.add_post('/api/upload-document', api_upload_document)
    app.router.add_post('/api/start-print', api_start_print)
    app.router.add_post('/api/compile-print-range', api_compile_print_range)
    app.router.add_post('/api/pause-print', api_pause_print)
    app.router.add_post('/api/finish-at-lift', api_finish_lift)
    app.router.add_post('/api/resume-print', api_resume_print)
    app.router.add_post('/api/stop-print', api_stop_print)
    app.router.add_get('/', index)
    app.router.add_static('/static/', STATIC_DIR)

    async def on_startup(app_instance):
        global main_loop
        main_loop = asyncio.get_running_loop()
        print(f"[PlotterApp] Running event loop bound for WebSocket: {main_loop}")
        if "--no-browser" not in sys.argv:
            def open_browser():
                import time, webbrowser
                time.sleep(1.0)
                try:
                    webbrowser.open(f'http://127.0.0.1:{port}')
                except Exception:
                    pass
            import threading
            threading.Thread(target=open_browser, daemon=True).start()

    app.on_startup.append(on_startup)
    return app


if __name__ == '__main__':
    port = 8080
    if len(sys.argv) > 1:
        port = int(sys.argv[1])
    app = make_app()
    web.run_app(app, host='127.0.0.1', port=port)
