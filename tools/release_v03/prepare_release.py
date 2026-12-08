#!/usr/bin/env python3
"""Prepare the already working Android Fonts 0.2 for release-candidate testing."""
import argparse, hashlib, json, os, re, shutil, subprocess, sys, tempfile
from pathlib import Path
from fontTools.ttLib import TTFont

HERE = Path(__file__).resolve().parent
DATA = Path(os.environ.get('XDG_DATA_HOME', Path.home()/'.local/share'))
MOD = 'CainAndroidFonts'
VERSION = '0.2.1'
CORE = ['Fonts/Mouse_Text.xnb','CainAndroidFonts.cs','EmojiMapData.cs']
FILES = ['build.txt','description.txt','description_workshop.txt','changelog.txt','FONT_NOTES.txt',
         'FontLicenses/OFL-1.1.txt','FontLicenses/Apache-2.0.txt','FontLicenses/NOTICE.txt']
FAMILIES = [('Roboto','https://github.com/googlefonts/roboto-3-classic'),
 ('Source Han Sans SC','https://github.com/adobe-fonts/source-han-sans'),
 ('Noto Sans CJK JP','https://github.com/notofonts/noto-cjk'),
 ('Noto Sans CJK KR','https://github.com/notofonts/noto-cjk'),
 ('Noto Color Emoji','https://github.com/googlefonts/noto-emoji')]

def digest(p):
    with p.open('rb') as f: return hashlib.file_digest(f,'sha256').hexdigest()

def get_font(family):
    out=subprocess.check_output(['fc-match','-f','%{family}\n%{file}\n%{index}\n',family+':style=Regular'],text=True).splitlines()
    if len(out)!=3 or family.casefold() not in [n.strip().casefold() for n in out[0].split(',')]:
        raise ValueError(f'Expected {family}, got {out}. No files changed.')
    path=Path(out[1]); index=int(out[2])&0xffff
    if family=='Noto Color Emoji':
        preferred=Path.home()/'.local/share/fonts/Android/NotoColorEmoji.ttf'
        if preferred.is_file(): path,index=preferred,0
    with TTFont(path,fontNumber=index,lazy=True) as font:
        info=font['name']; copyright=info.getDebugName(0); version=info.getDebugName(5)
        license_text=info.getDebugName(13) or ''; url=info.getDebugName(14) or ''
    s=(license_text+' '+url).lower()
    if 'open font license' in s or '/ofl' in s: license_id='OFL-1.1'
    elif 'apache' in s and ('2.0' in s or 'license-2.0' in s): license_id='Apache-2.0'
    else: raise ValueError(f'Unknown license metadata for {family}: {license_text!r} {url!r}. No files changed.')
    if not copyright: raise ValueError(f'Missing copyright metadata for {family}. No files changed.')
    return {'family':family,'copyright':copyright,'version':version,'license':license_id,'license_metadata':license_text,'license_url':url,'sha256':digest(path),'path':str(path),'face':index}

def make_notice(infos):
    parts=['ANDROID FONTS — THIRD-PARTY FONT NOTICES', '',
    'The packaged XNB contains rasterized and combined glyphs, not original font binaries.',
    'OFL-derived font resources are distributed under SIL Open Font License 1.1;',
    'Apache-derived font resources, if present, retain Apache 2.0 terms.',
    'The converted resource is named Mouse_Text, not an original or reserved font name.',
    'Font credits refer to the upstream typefaces; no affiliation or endorsement is implied.',
    'Changes: selected Unicode coverage, rasterization, atlas packing, glyph metrics, and emoji mapping.',
    'Full license texts accompany this notice.', '']
    for info,(_,url) in zip(infos,FAMILIES):
        parts += [info['family'],info['copyright'],info['version'] or 'Version not supplied',
                  'License: '+info['license'], 'Source: '+url, info['license_metadata'], '']
    return '\n'.join(parts)+'\n'

DESCRIPTION='''Android-inspired typography for Terraria.
Roboto, CJK fonts and Noto Color Emoji.
Client-side; no gameplay changes or extra font installation required.
Supports the main MouseText UI font, including signs and many tooltips. Emoji coverage is experimental.
Tested on Linux with Terraria 1.4.4.9. Windows and macOS testing pending.
Font credits: Google / Adobe and the respective font contributors. See FontLicenses for notices.
'''
WORKSHOP='''[h1]Android Fonts[/h1]
Android-inspired typography for Terraria.

[list]
[*]Roboto for Latin text and numbers.
[*]Source Han Sans and Noto Sans CJK for Chinese, Japanese and Korean coverage.
[*]Noto Color Emoji, including many combined emoji sequences.
[*]Client-side only. No additional font installation required.
[/list]

[h2]Scope[/h2]
Replaces the main MouseText UI font, including signs and many tooltips. Other game fonts are not replaced. Shared Han characters use Simplified Chinese glyph forms first. Some emoji sequences, text editing, tint and layout behavior may have limitations. No changes to world or player save formats.

[h2]Compatibility[/h2]
Tested on Ubuntu 26.04 with Terraria 1.4.4.9. Windows and macOS are intended targets but have not been verified. Other font mods may conflict.

[h2]Font credits[/h2]
[url=https://github.com/googlefonts/roboto-3-classic]Roboto[/url] | [url=https://github.com/adobe-fonts/source-han-sans]Source Han Sans[/url] | [url=https://github.com/notofonts/noto-cjk]Noto Sans CJK[/url] | [url=https://github.com/googlefonts/noto-emoji]Noto Color Emoji[/url]
Font notices and license texts are included in the mod. Not affiliated with Google or Adobe.

Author: Cain
'''

def rollback(project,backup):
    manifest=json.loads((backup/'manifest.json').read_text())
    for rel,exists in manifest['files'].items():
        target=project/rel
        if exists:
            if not (backup/rel).is_file(): raise ValueError('Incomplete backup: '+rel)
    for rel,exists in manifest['files'].items():
        target=project/rel
        if exists: target.parent.mkdir(parents=True,exist_ok=True); shutil.copy2(backup/rel,target)
        else: target.unlink(missing_ok=True)
    print('Restored pre-release metadata. Build + Reload.')

def prepare(project,backup):
    if not all((project/p).is_file() for p in CORE+['build.txt']): raise ValueError('Existing V0.2 project not found or incomplete: '+str(project))
    build=(project/'build.txt').read_text(encoding='utf-8')
    if not re.search(r'(?m)^version\s*=\s*0\.2(?:\.1)?\s*$',build): raise ValueError('Expected V0.2 or V0.2.1.')
    if not re.search(r'(?mi)^side\s*=\s*Client\s*$',build): raise ValueError('Expected client-side mod. No changes made.')
    hashes={p:digest(project/p) for p in CORE}
    infos=[get_font(family) for family,_ in FAMILIES]
    for info in infos: print(info['family'],info['version'],info['license'],flush=True)
    # The historical generator did not save input hashes; do not claim proven identity.
    print('Assumption: these are the same installed fonts used for V0.2 (default Source Han Sans SC).')
    if not backup.exists():
        backup.parent.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=backup.parent) as d:
            b=Path(d)/'snapshot'; b.mkdir(); flags={}
            for p in FILES:
                flags[p]=(project/p).is_file()
                if flags[p]: (b/p).parent.mkdir(parents=True,exist_ok=True); shutil.copy2(project/p,b/p)
            (b/'manifest.json').write_text(json.dumps({'files':flags,'core_sha256':hashes},indent=2))
            b.rename(backup)
    else:
        manifest=json.loads((backup/'manifest.json').read_text())
        if manifest['core_sha256']!=hashes: raise ValueError('Core changed since release backup; refusing to reuse backup.')
    contents={
        'build.txt':re.sub(r'(?m)^version\s*=\s*0\.2(?:\.1)?\s*$', 'version = '+VERSION,build),
        'description.txt':DESCRIPTION,'description_workshop.txt':WORKSHOP,
        'changelog.txt':'0.2.1 - Release candidate. Added workshop descriptions and font notices. No rendering changes.\n',
        'FONT_NOTES.txt':'See FontLicenses/NOTICE.txt and the full license texts.\n',
        'FontLicenses/NOTICE.txt':make_notice(infos),
        'FontLicenses/OFL-1.1.txt':(HERE/'OFL-1.1.txt').read_text(),
        'FontLicenses/Apache-2.0.txt':(HERE/'Apache-2.0.txt').read_text(),
    }
    with tempfile.TemporaryDirectory() as tmp:
        t=Path(tmp); old=t/'old'; old.mkdir()
        for rel in FILES:
            p=project/rel
            if p.is_file(): (old/rel).parent.mkdir(parents=True,exist_ok=True); shutil.copy2(p,old/rel)
        try:
            for rel,txt in contents.items():
                p=project/rel; p.parent.mkdir(parents=True,exist_ok=True)
                p.write_text(txt,encoding='utf-8')
            if hashes!={p:digest(project/p) for p in CORE}: raise RuntimeError('Core unexpectedly changed')
        except BaseException:
            for rel in FILES:
                if (old/rel).is_file(): shutil.copy2(old/rel,project/rel)
                else: (project/rel).unlink(missing_ok=True)
            raise
    report=backup/'release-inputs.json'; report.write_text(json.dumps({'fonts':infos,'core_sha256':hashes,'note':'Current inputs; original V0.2 source font hashes were not recorded.'},indent=2,ensure_ascii=False),encoding='utf-8')
    print('Prepared V'+VERSION+':',project)
    print('Core atlas and C# files unchanged (SHA-256 verified).')
    print('Backup:',backup,'\nInput report:',report)
    print('Build + Reload, verify sign rendering, then use Publish > Private or Friends Only for testing.')

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--sources',type=Path,default=DATA/'Terraria/tModLoader/ModSources')
    p.add_argument('--backup',type=Path,default=DATA/'Terraria/CainAndroidFonts-backup/v0.2-release')
    p.add_argument('--restore',action='store_true')
    a=p.parse_args(); project=a.sources.expanduser()/MOD; backup=a.backup.expanduser()
    try:
        if not project.is_dir(): raise ValueError('Project not found: '+str(project))
        if a.restore: rollback(project,backup)
        else: prepare(project,backup)
    except (ValueError,OSError,KeyError,RuntimeError,subprocess.CalledProcessError) as e: sys.exit('ERROR: '+str(e))
if __name__=='__main__': main()
