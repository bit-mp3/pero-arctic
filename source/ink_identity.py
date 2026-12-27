"""Reproduce the same local pen movements when text moves around the page.

The browser stores compact runs of UTF-16 IDs. Compilers read the ID of
the first code unit in each Python character. A checksum prevents draft
or template text from accidentally inheriting IDs from the main page.
"""
from array import array
from zlib import crc32


def decode_ids(text, book):
    """Validate metadata before expanding anything, including an imported file."""
    if not text or not isinstance(book,dict) or book.get('v')!=1:
        return None
    size,limit,runs=book.get('units'),book.get('next'),book.get('runs')
    if (type(size) is not int or type(limit) is not int or not len(text)<=size<=len(text)*2
            or not size<=limit<=0xffffffff or not isinstance(runs,list)
            or not 0<len(runs)<=2*size or len(runs)%2):
        return None
    encoded=text.encode('utf-16-le',errors='surrogatepass')
    if len(encoded)!=size*2 or crc32(encoded)!=book.get('crc'):
        return None
    count=0
    parts=[]
    for i in range(0,len(runs),2):
        start,n=runs[i:i+2]
        if type(start) is not int or type(n) is not int or start<0 or n<1 or start+n>limit:
            return None
        parts.append((start,start+n))
        count+=n
    if count!=size:
        return None
    end=0
    for left,right in sorted(parts):
        if left<end:
            return None
        end=right
    units=array('I')
    for start,stop in parts:
        units.extend(range(start,stop))
    if size==len(text):
        return units
    points=array('I')
    index=0
    for ch in text:
        points.append(units[index])
        index+=2 if ord(ch)>0xffff else 1
    return points


def ink_noise(identity,seed):
    """SplitMix64 output supplies independent jitter components in one step."""
    x=(identity+seed*0x9e3779b97f4a7c15+0x9e3779b97f4a7c15)&0xffffffffffffffff
    x=((x^(x>>30))*0xbf58476d1ce4e5b9)&0xffffffffffffffff
    x=((x^(x>>27))*0x94d049bb133111eb)&0xffffffffffffffff
    return x^(x>>31)
