#!/usr/bin/env python3
"""Update existing Android Fonts V0.2 / V0.2.1 metadata without changing rendering."""
import argparse, hashlib, json, os, re, shutil, sys, tempfile
from pathlib import Path
HERE=Path(__file__).resolve().parent
DATA=Path(os.environ.get('XDG_DATA_HOME', str(Path.home()/'.local/share')))
CORE=['Fonts/Mouse_Text.xnb','CainAndroidFonts.cs','EmojiMapData.cs']
LICENSES=['FontLicenses/NOTICE.txt','FontLicenses/OFL-1.1.txt','FontLicenses/Apache-2.0.txt','FONT_NOTES.txt']
FILES=['build.txt','description.txt','description_workshop.txt','changelog.txt','icon.png','icon_small.png','icon_workshop.png']+LICENSES

def digest(p):
    with p.open('rb') as f: return hashlib.file_digest(f,'sha256').hexdigest()
def hashes(p): return {f:digest(p/f) for f in CORE}
def snapshot(p,b):
    b.mkdir(parents=True,exist_ok=False)
    flags={}
    for f in FILES:
        q=p/f; flags[f]=q.is_file()
        if q.is_symlink(): raise ValueError('Refusing symlink: '+str(q))
        if flags[f]:
            (b/f).parent.mkdir(parents=True,exist_ok=True); shutil.copy2(q,b/f)
    (b/'manifest.json').write_text(json.dumps({'files':flags,'core':hashes(p)},indent=2))
def restore(p,b):
    m=json.loads((b/'manifest.json').read_text())
    if set(m['files'])!=set(FILES): raise ValueError('Invalid backup manifest')
    for f,exists in m['files'].items():
        if exists and not (b/f).is_file(): raise ValueError('Backup incomplete: '+f)
        if (p/f).is_symlink(): raise ValueError('Refusing symlink: '+f)
    for f,exists in m['files'].items():
        q=p/f
        if exists: q.parent.mkdir(parents=True,exist_ok=True); shutil.copy2(b/f,q)
        else: q.unlink(missing_ok=True)

def main():
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument('--sources',type=Path,default=DATA/'Terraria/tModLoader/ModSources')
    a.add_argument('--backup',type=Path,default=DATA/'Terraria/CainAndroidFonts-backup/v0.3-release')
    a.add_argument('--restore',action='store_true')
    args=a.parse_args(); p=args.sources.expanduser()/'CainAndroidFonts'; b=args.backup.expanduser()
    if not p.is_dir() or not all((p/f).is_file() for f in CORE+['build.txt']): raise ValueError('Existing V0.2 project not found: '+str(p))
    old=hashes(p)
    if args.restore:
        restore(p,b); print('Restored original metadata. Core files unchanged:', hashes(p)==old); return
    build=(p/'build.txt').read_text(encoding='utf-8-sig')
    if not re.search(r'(?m)^version\s*=\s*(?:0\.2(?:\.1)?|0\.3)\s*$',build): raise ValueError('Expected V0.2, V0.2.1 or V0.3')
    if not re.search(r'(?mi)^side\s*=\s*Client\s*$',build): raise ValueError('Expected client-side mod')
    if any((p/f).is_symlink() for f in FILES): raise ValueError('Refusing symlink in metadata')
    additions={}
    # Preserve previously generated notices, or generate them using the V0.2.1 helper.
    if not all((p/f).is_file() and (p/f).stat().st_size for f in LICENSES):
        import prepare_release as lic
        infos=[lic.get_font(family) for family,_ in lic.FAMILIES]
        additions={LICENSES[0]:lic.make_notice(infos).encode(),LICENSES[1]:(HERE/'OFL-1.1.txt').read_bytes(),LICENSES[2]:(HERE/'Apache-2.0.txt').read_bytes(),LICENSES[3]:b'See FontLicenses/NOTICE.txt and full license texts.\n'}
        print('Font notices generated using current installed font files; original input identity is not verified.')
    changes={'build.txt':re.sub(r'(?m)^version\s*=\s*(?:0\.2(?:\.1)?|0\.3)\s*$', 'version = 0.3',build).encode(), 'changelog.txt':b'0.3 - Multilingual descriptions and new artwork. No rendering changes.\n', **additions}
    for f in ['description.txt','description_workshop.txt']: changes[f]=(HERE/f).read_bytes()
    for f in ['icon.png','icon_small.png','icon_workshop.png']: changes[f]=(HERE/'assets'/f).read_bytes()
    b.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=b.parent) as td:
        snap=Path(td)/'snapshot'; snapshot(p,snap)
        if not b.exists(): shutil.copytree(snap,b)
        elif json.loads((b/'manifest.json').read_text())['core']!=old: raise ValueError('Core changed since first backup; use a new --backup path')
        try:
            for f,data in changes.items():
                q=p/f; q.parent.mkdir(parents=True,exist_ok=True)
                q.write_bytes(data)
            if hashes(p)!=old: raise RuntimeError('Rendering files changed unexpectedly')
        except BaseException:
            restore(p,snap); raise
    print('Prepared V0.3:',p)
    print('Rendering code and atlas SHA-256 unchanged.')
    print('Backup:',b)
    print('Workshop media (upload manually):',HERE/'media')
    print('Next: Build + Reload; test signs; Publish > Private.')
if __name__=='__main__':
    try: main()
    except (OSError,ValueError,KeyError,RuntimeError,ImportError) as e: sys.exit('ERROR: '+str(e))
