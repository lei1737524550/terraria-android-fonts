#!/usr/bin/env python3
"""Upgrade CainAndroidFonts 0.1 to 0.2 using local Noto Color Emoji.
Original XNB pages are kept byte-for-byte. No world files are touched.
"""
import argparse, io, os, re, shutil, struct, subprocess, sys, tempfile, hashlib
from pathlib import Path
from PIL import Image, ImageChops
from fontTools.ttLib import TTFont

NAME = 'CainAndroidFonts'
HERE = Path(__file__).resolve().parent
START, END = 0xE800, 0xF8FF
I = lambda n: struct.pack('<i', n)
F = lambda *v: struct.pack('<'+'f'*len(v), *v)
VS16 = 0xFE0F
# Preserve normal typography for text-default symbols (except the missing smiley).
BMP_DEFAULT = {0x231A,0x231B,0x23E9,0x23EA,0x23EB,0x23EC,0x23F0,0x23F3,0x25FD,0x25FE,0x2614,0x2615,0x263A,0x2648,0x2649,0x264A,0x264B,0x264C,0x264D,0x264E,0x264F,0x2650,0x2651,0x2652,0x2653,0x267F,0x2693,0x26A1,0x26AA,0x26AB,0x26BD,0x26BE,0x26C4,0x26C5,0x26CE,0x26D4,0x26EA,0x26F2,0x26F3,0x26F5,0x26FA,0x26FD,0x2705,0x270A,0x270B,0x2728,0x274C,0x274E,0x2753,0x2754,0x2755,0x2757,0x2795,0x2796,0x2797,0x27B0,0x27BF,0x2B1B,0x2B1C,0x2B50,0x2B55}

def v7(n):
    b=bytearray()
    while n>=128: b.append((n&127)|128); n>>=7
    b.append(n); return bytes(b)

def read7(data,pos):
    n=0
    for shift in range(0,35,7):
        x=data[pos]; pos+=1; n|=(x&127)<<shift
        if x<128: return n,pos
    raise ValueError('Invalid 7-bit int')

def base_header(data):
    if data[:6]!=b'XNBw\x05\x00' or struct.unpack_from('<i',data,6)[0]!=len(data):
        raise ValueError('Not the expected uncompressed V0.1 XNB')
    n,pos=read7(data,10); names=[]
    for _ in range(n):
        size,pos=read7(data,pos); names.append(data[pos:pos+size].decode()); pos+=size+4
    expected=['DynamicSpriteFontReader','Texture2DReader','ListReader','ListReader','ListReader','RectangleReader','CharReader','Vector3Reader']
    if n!=8 or not all(x in y for x,y in zip(expected,names)):
        raise ValueError('Unexpected XNB type readers; will not modify')
    shared,pos=read7(data,pos); root,pos=read7(data,pos)
    if shared!=0 or root!=1: raise ValueError('Unexpected XNB root')
    spacing,line=struct.unpack_from('<fi',data,pos); pos+=8
    if data[pos:pos+1]!=b'?': raise ValueError('Unexpected default character')
    pos+=1; count=struct.unpack_from('<i',data,pos)[0]
    if not (1<=count<=100 and 12<=line<=50): raise ValueError('Unexpected base metrics')
    return pos,count,line

def get_emoji_font(path=None):
    if path: return Path(path).expanduser()
    local=Path.home()/'.local/share/fonts/Android/NotoColorEmoji.ttf'
    if local.is_file(): return local
    return Path(subprocess.check_output(['fc-match','-f','%{file}','Noto Color Emoji'],text=True))

def extract(font):
    if 'CBDT' not in font or 'CBLC' not in font: raise ValueError('Need the CBDT/CBLC Noto Color Emoji TTF, not COLRv1')
    idx=max(range(len(font['CBLC'].strikes)),key=lambda i:font['CBLC'].strikes[i].bitmapSizeTable.ppemY)
    bitmaps=font['CBDT'].strikeData[idx]
    cmap=font.getBestCmap(); reverse={}
    for cp,g in sorted(cmap.items()): reverse.setdefault(g,cp)
    mappings={}
    def add(seq,g):
        if g in bitmaps: mappings.setdefault(tuple(seq),g)
    for cp,g in sorted(cmap.items()):
        if cp>=0x1F000 and cp<=0x1FAFF or cp in BMP_DEFAULT: add([cp],g)
        # Only explicit emoji presentation for text-default symbols.
        if cp>=0x20 and cp not in (0x200D,0xFE0E,0xFE0F): add([cp,VS16],g)
    # Ligatures from the font itself, including flags, skin tones, ZWJ families and keycaps.
    if 'GSUB' in font:
        for lookup in font['GSUB'].table.LookupList.Lookup:
            for sub in lookup.SubTable:
                if hasattr(sub,'ExtSubTable'): sub=sub.ExtSubTable
                for first,ligs in getattr(sub,'ligatures',{}).items():
                    for lig in ligs:
                        names=[first,*lig.Component]
                        if all(g in reverse for g in names):
                            seq=tuple(reverse[g] for g in names)
                            add(seq,lig.LigGlyph)
    # No ASCII-only ligature mapping; keep normal code and text unchanged.
    mappings={s:g for s,g in mappings.items() if any(cp>127 for cp in s)}
    # Verify the exact sign cases before writing anything.
    for t in ('😂','🤣','😭','☺','❤️','👍','🔥'):
        if tuple(map(ord,t)) not in mappings: raise ValueError('Emoji font lacks '+t)
    # Stable slot assignments, all mappings to the same bitmap share the same slot.
    gs=sorted(set(mappings.values()))
    if len(gs)>END-START+1: raise ValueError(f'{len(gs)} glyphs exceed reserved range; refuse partial build')
    slots={g:START+i for i,g in enumerate(gs)}
    return bitmaps, mappings, slots

def encode_page(atlas, rows):
    w,h=atlas.size; raw=atlas.tobytes()
    data=bytearray(v7(2)+I(0)+I(w)+I(h)+I(1)+I(len(raw))+raw)
    for index in (0,1):
        data+=v7(3)+I(len(rows))
        for g in rows: data+=struct.pack('<4i',*g[index])
    data+=v7(4)+I(len(rows))+b''.join(chr(g[2]).encode('utf-8') for g in rows)
    data+=v7(5)+I(len(rows))+b''.join(F(*g[3]) for g in rows)
    return bytes(data)

def make_pages(bitmaps,slots,line,ratio):
    base=round(line/1.35); height=max(12,round(base*ratio)); maxw=height*2
    W=H=1024; gap=2; x=y=gap; rowh=0; rows=[]; pages=[]
    atlas=Image.new('RGBA',(W,H))
    def flush():
        nonlocal atlas, rows,x,y,rowh
        if rows: pages.append(encode_page(atlas.crop((0,0,W,min(H,y+rowh+gap))),rows))
        atlas=Image.new('RGBA',(W,H)); rows=[]; x=y=gap; rowh=0
    for g,slot in sorted(slots.items(),key=lambda kv:kv[1]):
        bitmap=bitmaps[g]; bitmap.ensureDecompiled()
        with Image.open(io.BytesIO(bitmap.imageData)) as src:
            img=src.convert('RGBA')
        w=max(1,round(img.width*height/img.height)); h=height
        if w>maxw: w=maxw
        img=img.resize((w,h),Image.Resampling.LANCZOS)
        r,gg,b,a=img.split(); img=Image.merge('RGBA',(ImageChops.multiply(r,a),ImageChops.multiply(gg,a),ImageChops.multiply(b,a),a))
        if x+w+gap>W: x=gap; y+=rowh+gap; rowh=0
        if y+h+gap>H: flush()
        atlas.paste(img,(x,y))
        top=round((line-h)/2); adv=w+1
        rows.append(((x,y,w,h),(0,top,w,h),slot,(0.,float(adv),0.)))
        x+=w+gap; rowh=max(rowh,h)
    flush(); return pages

def write_map(path,mapping,slots):
    lines=['// Generated from local Noto Color Emoji. Render-time mapping only.', 'namespace CainAndroidFonts;', 'internal static class EmojiMapData', '{', '    internal const string Rows = @"']
    for seq,g in sorted(mapping.items()): lines.append(' '.join(f'{cp:X}' for cp in seq)+'='+f'{slots[g]:X}')
    lines+=['";', '}','']
    path.write_text('\n'.join(lines),encoding='utf-8')

def upgrade(args):
    root=args.sources.expanduser(); project=root/NAME
    if not project.is_dir(): raise ValueError(f'Existing V0.1 project not found: {project}')
    backup=args.backup.expanduser(); build=project/'build.txt'
    paths=['Fonts/Mouse_Text.xnb',NAME+'.cs','build.txt','description.txt']
    newpaths=paths+['EmojiMapData.cs']
    if args.restore:
        if not all((backup/p).is_file() for p in paths): raise ValueError('No complete V0.1 backup')
        for p in paths: shutil.copy2(backup/p,project/p)
        (project/'EmojiMapData.cs').unlink(missing_ok=True)
        print('Restored V0.1 source files. Build + Reload.'); return
    if not backup.exists():
        if not re.search(r'^version\s*=\s*0\.1\s*$',build.read_text(),re.M): raise ValueError('Expected V0.1. No changes made.')
        if (project/'EmojiMapData.cs').exists(): raise ValueError('Unexpected EmojiMapData.cs; no changes made.')
        with tempfile.TemporaryDirectory(dir=backup.parent if backup.parent.exists() else None) as td:
            staged=Path(td)/'v01'; staged.mkdir()
            for p in paths: (staged/p).parent.mkdir(parents=True,exist_ok=True); shutil.copy2(project/p,staged/p)
            backup.parent.mkdir(parents=True,exist_ok=True); shutil.copytree(staged,backup)
    if not all((backup/p).is_file() for p in paths): raise ValueError('Incomplete backup; no changes made.')
    if not re.search(r'^version\s*=\s*0\.[12]\s*$',build.read_text(),re.M): raise ValueError('Unexpected current version')
    base=(backup/paths[0]).read_bytes(); pos,count,line=base_header(base)
    path=get_emoji_font(args.emoji_font); print('Emoji font:',path,flush=True)
    with tempfile.TemporaryDirectory(prefix='cain-emoji-') as td:
        tmp=Path(td); (tmp/'Fonts').mkdir()
        with TTFont(path) as font:
            bitmaps,mapping,slots=extract(font)
            pages=make_pages(bitmaps,slots,line,args.emoji_scale)
        added=b''.join(pages)
        out=base[:6]+I(len(base)+len(added))+base[10:pos]+I(count+len(pages))+base[pos+4:]+added
        assert out[pos+4:len(base)]==base[pos+4:]
        (tmp/paths[0]).write_bytes(out)
        shutil.copy2(HERE/'CainAndroidFonts.cs',tmp/paths[1])
        (tmp/paths[2]).write_text(re.sub(r'(?m)^version\s*=\s*0\.1\s*$', 'version = 0.2', (backup/paths[2]).read_text()),encoding='utf-8')
        (tmp/paths[3]).write_text('Android-inspired UI fonts with experimental Noto Color Emoji support. Client-side only.\n',encoding='utf-8')
        write_map(tmp/'EmojiMapData.cs',mapping,slots)
        print(f'{len(slots)} color glyphs, {len(mapping)} Unicode mappings, {len(pages)} additional pages',flush=True)
        print(f'Original glyph page bytes preserved; added {len(added)/1048576:.1f} MiB',flush=True)
        # Keep a rollback snapshot of the files changed in this run.
        snapshot=tmp/'rollback'; snapshot.mkdir()
        for p in newpaths:
            if (project/p).is_file(): (snapshot/p).parent.mkdir(parents=True,exist_ok=True); shutil.copy2(project/p,snapshot/p)
        try:
            for p in newpaths: shutil.copy2(tmp/p,project/p)
        except BaseException:
            for p in newpaths:
                if (snapshot/p).is_file(): shutil.copy2(snapshot/p,project/p)
                else: (project/p).unlink(missing_ok=True)
            raise
    print('Updated:',project); print('Backup:',backup); print('Build + Reload in tModLoader.')

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    data=Path(os.environ.get('XDG_DATA_HOME',Path.home()/'.local/share'))
    parser.add_argument('--sources',type=Path,default=data/'Terraria/tModLoader/ModSources')
    parser.add_argument('--backup',type=Path,default=data/'Terraria/CainAndroidFonts-backup/v0.1')
    parser.add_argument('--emoji-font',type=Path)
    parser.add_argument('--emoji-scale',type=float,default=1.0,choices=[.8,.9,1.,1.1,1.2])
    parser.add_argument('--restore',action='store_true')
    try: upgrade(parser.parse_args())
    except (ValueError,OSError,KeyError) as exc: sys.exit('ERROR: '+str(exc))
if __name__=='__main__': main()
