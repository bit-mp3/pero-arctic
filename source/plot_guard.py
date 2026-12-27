"""Allow only Arctic pen moves through the regular print route. No port I/O."""
import math
import re

_WORD=re.compile(r'[XYZF]-?\d{1,6}(?:\.\d{1,6})?')
_WAIT=re.compile(r'G4 P\d{1,2}(?:\.\d{1,6})?')
_HEADER={'G21','G90','G94'}


def validate(rows,up,down,*,network=False,limits=None,observer=None):
    if not isinstance(rows,(list,tuple)) or not rows or len(rows)>1500000:
        raise ValueError('Проверьте объём команд.')
    if not all(math.isfinite(z) and -25<=z<=25 for z in (up,down)):
        raise ValueError('Проверьте высоту и касание пера.')
    lo,hi=min(up,down)-.0051,max(up,down)+.0051
    configured=set()
    z=None
    speed=None
    moved=False
    count=0
    bounds=limits or (-2000,-2000,2000,2000)
    for i,raw in enumerate(rows,1):
        if not isinstance(raw,str) or len(raw)>1024 or '\n' in raw or '\r' in raw:
            raise ValueError(f'Некорректная строка {i}.')
        line=raw.partition(';')[0].strip()
        if not line:continue
        count+=1
        if line in _HEADER:
            configured.add(line)
            continue
        if _WAIT.fullmatch(line) and 0<=float(line[4:])<=10:continue
        if not line.startswith('G1 ') or len(line)>96 or not {'G21','G90'}<=configured:
            raise ValueError(f'Строка {i}. Допустимы только команды пера в миллиметрах, G90 и G1.')
        values={}
        for word in line.split()[1:]:
            if not _WORD.fullmatch(word) or word[0] in values:
                raise ValueError(f'Строка {i}. Неизвестный параметр перемещения.')
            values[word[0]]=float(word[1:])
        if 'F' in values:speed=values['F']
        if not speed or not 1<=speed<=15000 or not values.keys()&{'X','Y','Z'}:
            raise ValueError(f'Строка {i}. Проверьте подачу и координаты.')
        if 'Z' in values:
            if z is None and (moved or abs(values['Z']-up)>.0051 or 'X' in values or 'Y' in values):
                raise ValueError('Перед первым перемещением перо должно быть поднято. Проверьте профиль Z.')
            z=values['Z']
            if not lo<=z<=hi or 'G94' not in configured:
                raise ValueError(f'Строка {i}. Проверьте уровень пера и подачу в мм/мин.')
        if z is None or 'G94' not in configured:
            raise ValueError('Для печати нужен полный профиль пера с G94 и начальным подъёмом.')
        for j,axis in enumerate('XY'):
            if axis in values:
                moved=True
                if not bounds[j]-.0001<=values[axis]<=bounds[j+2]+.0001:
                    raise ValueError(f'Строка {i}. {axis}={values[axis]:g} вне заданного хода.')
        if observer is not None:observer.add(values,speed)
    if not count:raise ValueError('Нет команд для печати.')
    if z is not None and abs(z-up)>.0051:
        raise ValueError('Печать должна завершаться с поднятым пером.')
    return count

