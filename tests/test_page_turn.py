"""Exercise cache reuse and measure turning pages in the same Rust build."""
import asyncio
import copy
import json
from pathlib import Path
from statistics import median
import sys
from time import perf_counter

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root/'source'))
from desktop_launcher import load_backend
from text_layout_cache import TextLayoutCache

backend = load_backend()
backend.serial_engine.connect = lambda *a, **k: False
font_id = 'font_01'
line = 'Десять листов. Числа 12 и 34.'
payload = {
    'page': {'preset':'A4', 'width':210, 'height':297, 'margin_left':12,
             'margin_right':12, 'margin_top':14, 'margin_bottom':14},
    'text': {'content':'\n'.join([line]*312), 'font_id':font_id, 'size':5, 'line_spacing':8},
    'realism': {'layout_seed':1777},
    'view_only':True,
}

class Request:
    def __init__(self, data):
        self.data = data
    async def json(self):
        return copy.deepcopy(self.data)

async def request(source, page):
    reply = await backend.api_compile_document(Request({**source, 'active_page_idx':page}))
    result = json.loads(reply.body)
    assert result['success'], result
    return result

async def main():
    original = backend.font_engine.layout_text_pages
    calls = 0
    def count(*args, **kwargs):
        nonlocal calls
        calls += 1
        return original(*args, **kwargs)
    backend.font_engine.layout_text_pages = count

    backend.text_layout_cache = TextLayoutCache()
    first = await request(payload, 0)
    assert first['total_pages'] >= 10, first['total_pages']
    assert calls == 1 and backend.text_layout_cache.entry
    indexes = (1,3,5,7,9,0,2,4,6,8,9,1)
    before, after, cold_result = [], [], {}
    for page in indexes:
        backend.text_layout_cache.entry = None
        start = perf_counter()
        cold_result[page] = await request(payload, page)
        before.append((perf_counter()-start)*1000)
    assert calls == 1+len(indexes)
    await request(payload, 0)
    count_after = calls
    for page in indexes:
        start = perf_counter()
        result = await request(payload, page)
        after.append((perf_counter()-start)*1000)
        assert result == cold_result[page],page
    assert calls == count_after, (calls,count_after)

    # The compact editor response omits only the duplicate field. Other API callers retain it.
    slim = await request({**payload,'editor_response':True},0)
    assert slim == {key:value for key,value in first.items() if key!='strokes'}
    edited = copy.deepcopy(payload)
    edited['text']['content'] = 'Новая строка\n'+edited['text']['content']
    await request(edited,0)
    assert calls == count_after+1
    edited['page']['margin_left'] += 5
    await request(edited,1)
    assert calls == count_after+2
    # Replacing a font under the same id also invalidates the layout.
    backend.font_engine.fonts[font_id] = copy.deepcopy(backend.font_engine.fonts[font_id])
    await request(edited,1)
    assert calls == count_after+3
    fixture={'base64':'AA==','x':1,'y':1,'width':2,'height':2,'wrap':False}
    image_calls=[]
    def vectorize(data,x,*args,**kwargs):
        image_calls.append(x)
        return [[[x,1],[x,2]]]
    backend.image_engine.process_image=vectorize
    pictures={**payload,'images':[{**fixture,'x':3,'page':0},{**fixture,'x':17,'page':1}]}
    pic=await request(pictures,1)
    assert image_calls==[17]
    assert pic['strokes'][-1]==[[17,1],[17,2]]
    stats={'total_pages':first['total_pages'],'cold_switch_ms':median(before),'warm_switch_ms':median(after),'cold_samples':before,'warm_samples':after}
    (root/'page-turn-results.json').write_text(json.dumps(stats,indent=2),encoding='utf-8')
    print(f"{first['total_pages']} pages: {median(before):.1f} ms -> {median(after):.1f} ms (backend); identical pages, edit/font invalidation and image ownership PASS")
if __name__ == "__main__":
    asyncio.run(main())
