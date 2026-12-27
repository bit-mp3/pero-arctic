"""School problem layout: given/find at left and an optional illustration area."""
def render_problem_layout(config, engine, font_id, size, spacing, width, height, left, top, right, bottom, double, realism=None,humanize=None):
    if not isinstance(config, dict) or not config.get('enabled'):
        return [], [], None
    top=max(0,min(60,float(config.get('top_margin',min(top,5)))))
    usable = (width / 2 - 8 - left) if double else width - left - right
    sidebar = min(max(25, float(config.get('width', 45))), usable * .45)
    if usable < 65:
        raise ValueError('Для шаблона задачи нужен лист шире 65 мм между полями.')
    from problem_fields import normalize_fields, math_row
    page_top = top
    intro = str(config.get('intro', '')).strip()
    intro_strokes = []
    intro_height = 0
    intro_lines=[]
    intro_size=max(2,min(30,float(config.get('intro_size',size))))
    intro_spacing=max(.5,min(80,float(config.get('intro_spacing',spacing))))
    if intro:
        if len(intro)>12000:
            raise ValueError('Слишком длинный текст перед шаблоном задачи.')
        intro_pages, intro_lines = engine.layout_text_pages(intro,font_id,intro_size,intro_spacing,
            usable,height-top-bottom-25,0,0,0,0,False,[],humanize or {},
            {'_layout_seed':1777,'paragraph_indent':0,'standalone_math_alignment':'left',**{k:v for k,v in (realism or {}).items() if k in ('variant_cycle','ink_studio','compact_lines','compact_seed','compact_gap_mm','compact_formula_spacing','line_start_drift_mm','line_waviness','left_jitter','spacing_variation','_guide_step','_guide_origin')},'_guide_origin':float((realism or {}).get('_guide_origin',0))-top,'compact_lines':config.get('intro_compact',(realism or {}).get('compact_lines',False))},return_lines=True)
        if len(intro_pages)>1:
            raise ValueError('Текст перед задачей не помещается на первом листе.')
        ink_bottom=max((p[1] for st in intro_pages[0] for p in st),default=size)
        intro_height=max(ink_bottom,max((line['y'] for line in intro_lines),default=size))+5
        intro_strokes=[[[round(x+left,3),round(y+top,3)] for x,y in st] for st in intro_pages[0]]
        top+=intro_height
        if height-top-bottom<25:
            raise ValueError('После текста не осталось места для шаблона задачи.')
    size=max(2,min(30,float(config.get('given_size',size))))
    spacing=max(.5,min(80,float(config.get('given_spacing',spacing))))
    given_entries, find_entries = normalize_fields(config.get('given', ''), config.get('find', ''))
    given='\n'.join(math_row(row) for row in given_entries)
    find=', '.join(math_row(row) for row in find_entries)
    given_label=str(config.get('given_label','Дано:'))
    find_label=str(config.get('find_label','Найти:'))
    given_text=(given_label+'\n' if given_label else '')+given
    find_text=(find_label+'\n' if find_label else '')+find
    text = given_text + ('\n'+find_text if find else '')
    if len(text) > 6000:
        raise ValueError('В блоке «Дано» слишком много текста.')
    line_height = spacing
    pages, lines = engine.layout_text_pages(text, font_id, size, line_height, sidebar - 4,
        height - top - bottom - 4, 0, 0, 0, 0, False, [], humanize or {},
        {'_layout_seed':1777,'paragraph_indent':0,'hyphenation':True,'standalone_math_alignment':'left',**{k:v for k,v in (realism or {}).items() if k in ('variant_cycle','ink_studio','compact_lines','compact_seed','compact_gap_mm','compact_formula_spacing','line_start_drift_mm','line_waviness','left_jitter','spacing_variation','_guide_step','_guide_origin')},'_guide_origin':float((realism or {}).get('_guide_origin',0))-top,'compact_lines':config.get('given_compact',(realism or {}).get('compact_lines',False))},return_lines=True)
    if len(pages) > 1:
        raise ValueError('Блок «Дано» не помещается. Сократите текст или уменьшите размер почерка.')
    block_h = max(20, max((line['y'] for line in lines), default=size) + 3)
    strokes = [[[round(p[0]+left,3),round(p[1]+top,3)] for p in stroke] for stroke in pages[0]]
    divider_x = left + sidebar
    strokes.append([[divider_x, top], [divider_x, top + block_h]])
    if find:
        offset = len((given_text+'\n').encode('utf-16-le'))//2
        find_line = next((line for line in lines if line['char_start'] <= offset <= line['char_end']), None)
        if find_line:
            y = top + find_line['y'] - size - 1
            strokes.append([[left, y], [divider_x, y]])
    obstacles = [{'x': left, 'y': top, 'width': sidebar, 'height': block_h, 'wrap_margin': 2, 'page': 0}]
    diagram_h = max(0, min(90, float(config.get('diagram_height', 45))))
    rect = {'x': divider_x+5, 'y': top, 'width': usable-sidebar-5, 'height': diagram_h}
    if diagram_h:
        obstacles.append({**rect, 'wrap_margin': 2, 'page': 0})
    if intro_height:
        obstacles.append({'x':left,'y':page_top,'width':usable,'height':intro_height,'wrap_margin':1,'page':0})
    placement = config.get('solution_position', 'beside')
    solution_y = top + (max(block_h, diagram_h) if placement == 'below' else diagram_h) + 5
    if placement == 'beside':
        obstacles[0]['height'] = max(block_h, diagram_h + line_height * 2)
    if placement == 'below':
        obstacles.append({'x':left,'y':top,'width':usable,'height':max(block_h,diagram_h),'wrap_margin':3,'page':0})
    edit_regions=[{'field':'given','x':left,'y':top,'width':sidebar,'height':block_h}]
    if intro_height:edit_regions.append({'field':'intro','x':left,'y':page_top,'width':usable,'height':intro_height})
    def shifted_lines(items,dx,dy):
        # View metadata only; the original paths and their order remain untouched.
        import copy
        result=copy.deepcopy(items)
        for line in result:
            line['y']+=dy
            for key in ('x_start','x_end'):line[key]+=dx
            for caret in line.get('caret_positions',[]):caret['x']+=dx
            for region in line.get('formula_regions',[]):
                region['x']+=dx;region['y']+=dy
                if 'baseline' in region:region['baseline']+=dy
                if 'prefix_x' in region:region['prefix_x']+=dx
        return result
    layers=[{'source':intro,'offset':0,'max_x':left+usable,'lines':shifted_lines(intro_lines,left,page_top)},
            {'source':text,'offset':len(intro_strokes),'max_x':left+sidebar-4,'lines':shifted_lines(lines,left,top)}]
    for layer in layers:layer['runs']=[r for line in layer['lines'] for r in line.get('glyph_ranges',[])]
    return intro_strokes+strokes, obstacles, {'text_layers':layers,'edit_regions':edit_regions,'intro_height':intro_height,'block_top':top,'solution_y':solution_y, 'solution_position':placement, 'given_height': block_h, 'diagram': rect, 'given_entries': given_entries, 'find_entries': find_entries}
