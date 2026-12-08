#!/usr/bin/env python3
"""Local prototype builder. Does not change installed game or fonts."""
import argparse, io, os, struct, subprocess, sys, tempfile, shutil
from pathlib import Path
try:
    from PIL import Image, ImageDraw, ImageFont
    from fontTools.ttLib import TTFont
except ImportError:
    sys.exit('Install dependencies: sudo apt install python3-pil python3-fonttools fonts-noto-cjk')

NAME='CainAndroidFonts'
I=lambda n: struct.pack('<i',n)
F=lambda *n: struct.pack('<'+'f'*len(n),*n)
def v7(n):
    b=bytearray()
    while n>=128:
        b.append((n&127)|128); n>>=7
    b.append(n); return bytes(b)
def string(s):
    b=s.encode('utf-8'); return v7(len(b))+b
XNA='Microsoft.Xna.Framework, Version=4.0.0.0, Culture=neutral, PublicKeyToken=842cf8be1de50553'
GFX=XNA.replace('Microsoft.Xna.Framework,','Microsoft.Xna.Framework.Graphics,',1)
P='Microsoft.Xna.Framework.Content.'
RECT='Microsoft.Xna.Framework.Rectangle, '+XNA
VEC='Microsoft.Xna.Framework.Vector3, '+XNA
CHAR='System.Char, mscorlib, Version=4.0.0.0, Culture=neutral, PublicKeyToken=b77a5c561934e089'
READERS=['ReLogic.Graphics.DynamicSpriteFontReader, ReLogic',P+'Texture2DReader, '+GFX,
         P+'ListReader`1[['+RECT+']], '+XNA, P+'ListReader`1[['+CHAR+']], '+XNA,
         P+'ListReader`1[['+VEC+']], '+XNA, P+'RectangleReader, '+XNA,
         P+'CharReader, '+XNA, P+'Vector3Reader, '+XNA]

def font(family, size):
    result=subprocess.check_output(['fc-match','-f','%{family}\n%{file}\n%{index}\n',family+':style=Regular'],text=True).splitlines()
    if len(result)!=3 or family.casefold() not in result[0].casefold().split(','):
        raise RuntimeError(f'Font not found: {family}; got {result}')
    fname=result[1]; idx=int(result[2]) & 0xffff
    with TTFont(fname,fontNumber=idx,lazy=True) as tt:
        cmap=set(tt.getBestCmap())
    face=ImageFont.truetype(fname,size,index=idx)
    # Prefer default variation instance if fontconfig matched a named instance.
    print(f'{family}: {fname} (face {idx}, {len(cmap)} chars)',flush=True)
    return face,cmap

def choose(cp, fonts):
    # shared Han uses SC first, kana uses JP, Hangul uses KR.
    if 0x3040<=cp<=0x30ff or 0x31f0<=cp<=0x31ff or 0xff66<=cp<=0xff9f:
        order=[2,0,1,3]
    elif 0x1100<=cp<=0x11ff or 0x3130<=cp<=0x318f or 0xa960<=cp<=0xa97f or 0xac00<=cp<=0xd7ff:
        order=[3,0,1,2]
    else:
        order=[0,1,2,3]
    for i in order:
        face,cmap=fonts[i]
        if cp in cmap: return face
    return None

def write_xnb(path, size, chinese):
    fonts=[font('Roboto',size),font(chinese,size),font('Noto Sans CJK JP',size),font('Noto Sans CJK KR',size)]
    ranges=[(0x20,0x2ff),(0x370,0x52f),(0x1100,0x11ff),(0x1e00,0x27ff),(0x2e80,0x33ff),(0x3400,0x4dbf),(0x4e00,0x9fff),(0xa960,0xa97f),(0xac00,0xd7ff),(0xf900,0xfaff),(0xfe10,0xfe6f),(0xff00,0xffef)]
    cps=sorted({cp for lo,hi in ranges for cp in range(lo,hi+1)})
    import unicodedata
    cps=[cp for cp in cps if unicodedata.category(chr(cp))[0] not in 'CM' or unicodedata.category(chr(cp))[0]=='M']
    # 2048 pixel atlas pages, shelf packing, 2px border avoids neighbor bleeding.
    W=2048; H=2048; gap=2; baseline=round(size*1.0); line=round(size*1.35)
    pages=[]; atlas=Image.new('L',(W,H)); glyph=[]; x=y=gap; rowh=0
    def flush():
        nonlocal atlas,glyph,x,y,rowh
        if not glyph: return
        h=min(H, max(4,y+rowh+gap)); a=atlas.crop((0,0,W,h)); raw=Image.merge('RGBA',(a,a,a,a)).tobytes()
        # Texture2DReader (Color, dimensions, one mip level)
        data=bytearray(v7(2)+I(0)+I(W)+I(h)+I(1)+I(len(raw))+raw)
        n=len(glyph)
        for key in (0,1):
            data+=v7(3)+I(n)
            for g in glyph: data+=struct.pack('<4i',*g[key])
        data+=v7(4)+I(n)+b''.join(g[2].encode('utf-8') for g in glyph)
        data+=v7(5)+I(n)+b''.join(F(*g[3]) for g in glyph)
        pages.append(data)
        atlas=Image.new('L',(W,H)); glyph=[]; x=y=gap; rowh=0
    total=0
    for cp in cps:
        face=choose(cp,fonts)
        if face is None: continue
        ch=chr(cp)
        l,t,r,b=face.getbbox(ch,anchor='ls')
        w=max(1,r-l); h=max(1,b-t)
        if x+w+gap>W: x=gap; y+=rowh+gap; rowh=0
        if y+h+gap>H: flush()
        tile=Image.new('L',(w,h)); ImageDraw.Draw(tile).text((-l,-t),ch,font=face,anchor='ls',fill=255)
        atlas.paste(tile,(x,y))
        adv=float(face.getlength(ch))
        # Draw offset relative to baseline; keep advance independent of actual ink width.
        glyph.append(((x,y,w,h),(l,baseline+t,w,h),ch,(0.,adv,0.)))
        x+=w+gap; rowh=max(rowh,h); total+=1
    flush()
    data=bytearray(v7(len(READERS)))
    for reader in READERS: data+=string(reader)+I(0)
    data+=v7(0)+v7(1)+F(0.)+I(line)+b'?'+I(len(pages))
    for p in pages: data+=p
    with path.open('wb') as f: f.write(b'XNBw\x05\x00'+I(len(data)+10)); f.write(data)
    print(f'{total} glyphs, {len(pages)} atlas pages, {path.stat().st_size/1048576:.1f} MiB, line spacing {line}',flush=True)

CS='''using ReLogic.Content;
using ReLogic.Graphics;
using Terraria;
using Terraria.GameContent;
using Terraria.ModLoader;

namespace CainAndroidFonts;

public class CainAndroidFonts : Mod
{
    private Asset<DynamicSpriteFont> original;
    private Asset<DynamicSpriteFont> replacement;

    public override void Load()
    {
        if (Main.dedServ) return;
        replacement = Assets.Request<DynamicSpriteFont>("Fonts/Mouse_Text", AssetRequestMode.ImmediateLoad);
        original = FontAssets.MouseText;
        Logger.Info($"Original MouseText line spacing: {original.Value.LineSpacing}; new: {replacement.Value.LineSpacing}");
        FontAssets.MouseText = replacement;
    }

    public override void Unload()
    {
        if (original != null && ReferenceEquals(FontAssets.MouseText, replacement))
            FontAssets.MouseText = original;
        original = null;
        replacement = null;
    }
}
'''
# Qualify ReferenceEquals to avoid any ambiguity.
CS=CS.replace('ReferenceEquals(', 'object.ReferenceEquals(')

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--size',type=int,default=20,choices=range(12,33),metavar='12..32')
    p.add_argument('--chinese',choices=['Source Han Sans SC','MiSans'],default='Source Han Sans SC')
    p.add_argument('--sources',type=Path,default=Path(os.environ.get('XDG_DATA_HOME',Path.home()/'.local/share'))/'Terraria/tModLoader/ModSources')
    args=p.parse_args(); root=args.sources.expanduser()
    if not root.is_dir(): sys.exit(f'ModSources not found: {root}\nOpen Workshop > Develop Mods > Open Sources and pass --sources PATH')
    target=root/NAME
    if target.exists(): sys.exit(f'Refusing to overwrite existing project: {target}\nRename it manually if you want to regenerate.')
    # Build outside the source tree; only expose complete project on success.
    with tempfile.TemporaryDirectory(prefix='cain-font-') as tmp:
        work=Path(tmp)/NAME; (work/'Fonts').mkdir(parents=True)
        write_xnb(work/'Fonts/Mouse_Text.xnb',args.size,args.chinese)
        (work/(NAME+'.cs')).write_text(CS,encoding='utf-8')
        (work/'build.txt').write_text('displayName = Android Fonts\nauthor = Cain\nversion = 0.1\nside = Client\n',encoding='utf-8')
        (work/'description.txt').write_text('Experimental Android-inspired UI font replacement. Local prototype; not ready for publication.\n',encoding='utf-8')
        (work/'description_workshop.txt').write_text('Android-inspired UI typography for Terraria. Experimental prototype.\n',encoding='utf-8')
        (work/(NAME+'.csproj')).write_text('<Project Sdk="Microsoft.NET.Sdk">\n  <Import Project="..\\tModLoader.targets" />\n  <PropertyGroup>\n    <AssemblyName>CainAndroidFonts</AssemblyName>\n    <TargetFramework>net8.0</TargetFramework>\n    <LangVersion>latest</LangVersion>\n  </PropertyGroup>\n</Project>\n',encoding='utf-8')
        icon=Image.new('RGBA',(80,80),(36,47,57,255)); d=ImageDraw.Draw(icon); f=fonts_icon=font('Roboto',44)[0]; d.text((40,39),'Aa',font=f,fill=(237,245,239),anchor='mm'); icon.save(work/'icon.png')
        (work/'FONT_NOTES.txt').write_text('Local test only. Before publishing, verify font redistribution terms and include the appropriate notices for Roboto, Source Han Sans / MiSans and Noto Sans CJK.\n',encoding='utf-8')
        shutil.copytree(work,target)
    print(f'Created: {target}\nOpen tModLoader > Workshop > Develop Mods > Android Fonts > Build + Reload')
if __name__=='__main__':
    main()
