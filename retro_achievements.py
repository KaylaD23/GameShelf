"""Safe RetroAchievements enablement for supported standalone emulators.

This does not log users in, share credentials, or touch unsupported emulators.
Only *existing* emulator config files are changed, once the emulator has created
its own settings. All unrelated config settings are preserved.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import os
import re
import tempfile

SUPPORTED = {
    'duckstation': ('DuckStation', 'Cheevos', 'Enabled', 'true'),
    'pcsx2': ('PCSX2', 'Achievements', 'Enabled', 'true'),
    'ppsspp': ('PPSSPP', 'Achievements', 'AchievementsEnable', 'True'),
    'dolphin': ('Dolphin', 'Achievements', 'Enabled', 'True'),
    'flycast': ('Flycast', 'achievements', 'Enabled', 'true'),
}

# Luna has official RA integration, but its settings are not an ordinary INI flag
# verified by GameShelf. Never guess a key or copy account credentials.
MANUAL_SETUP = {
    'luna_project64': ("Luna's Project64", 'Open Luna, use its RetroAchievements login/settings menu, and sign in there.'),
}


@dataclass(frozen=True)
class Result:
    key: str
    status: str  # enabled, already_enabled, config_not_found, missing_executable, unsupported, error
    message: str
    config_path: Path | None = None


def paths_for(key: str, executable: str | Path, env=None) -> list[Path]:
    """Known Windows portable/standard paths. Never search arbitrary drives."""
    if key not in SUPPORTED:
        return []
    p=Path(executable).expanduser()
    home=p.parent
    env=os.environ if env is None else env
    profile=Path(env.get('USERPROFILE') or str(Path.home()))
    docs=profile/'Documents'
    appdata=Path(env.get('APPDATA') or (profile/'AppData'/'Roaming'))
    local=Path(env.get('LOCALAPPDATA') or (profile/'AppData'/'Local'))
    mapping={
        'duckstation': [
            home/'settings.ini', home/'portable'/'settings.ini', home/'user'/'settings.ini',
            docs/'DuckStation'/'settings.ini', appdata/'DuckStation'/'settings.ini',
            local/'DuckStation'/'settings.ini',
        ],
        'pcsx2': [
            home/'inis'/'PCSX2.ini', home/'PCSX2.ini',
            docs/'PCSX2'/'inis'/'PCSX2.ini', appdata/'PCSX2'/'inis'/'PCSX2.ini',
        ],
        'ppsspp': [
            home/'memstick'/'PSP'/'SYSTEM'/'ppsspp.ini',
            home/'PSP'/'SYSTEM'/'ppsspp.ini',
            docs/'PPSSPP'/'PSP'/'SYSTEM'/'ppsspp.ini',
            appdata/'PPSSPP'/'PSP'/'SYSTEM'/'ppsspp.ini',
        ],
        'dolphin': [
            home/'User'/'Config'/'Achievements.ini',
            docs/'Dolphin Emulator'/'Config'/'Achievements.ini',
            appdata/'Dolphin Emulator'/'Config'/'Achievements.ini',
        ],
        'flycast': [
            home/'emu.cfg',
            local/'Flycast'/'emu.cfg',
            appdata/'Flycast'/'emu.cfg',
            docs/'Flycast'/'emu.cfg',
        ],
    }
    return list(dict.fromkeys(mapping[key]))


def matching_configs(key: str, executable: str | Path, env=None) -> list[Path]:
    """Find plausible configs without assuming the first file belongs to this emulator."""
    candidates=paths_for(key,executable,env)
    existing=[p for p in candidates if p.is_file()]
    if existing:
        return existing
    # Dolphin creates the achievements file lazily. Only trust an existing
    # profile with Dolphin.ini, never an arbitrary Documents folder.
    if key=='dolphin':
        return [p for p in candidates if (p.parent/'Dolphin.ini').is_file()]
    return []


def locate_config(key: str, executable: str | Path, env=None) -> Path | None:
    """Use an unambiguous config. Never silently change the wrong profile."""
    matches=matching_configs(key,executable,env)
    return matches[0] if len(matches)==1 else None


def _config_choice(key: str, executable: str | Path, env=None) -> tuple[Path | None,Result | None]:
    paths=matching_configs(key,executable,env)
    if not paths:
        return None,Result(key,'config_not_found',
                           'Open and close the emulator once to create its settings.')
    if len(paths)>1:
        # No secrets or file contents appear in this message.
        return None,Result(key,'ambiguous_config',
                           'Multiple possible emulator profiles found. Select the correct one inside the emulator; GameShelf did not modify either.', None)
    return paths[0],None


def _setting_value(content: str, section: str, option: str) -> str | None:
    current=None
    for line in content.splitlines():
        head=re.match(r'^\s*\[([^\]]+)\]',line)
        if head:
            current=head.group(1).casefold()
            continue
        if current!=section.casefold():
            continue
        match=re.match(r'^\s*'+re.escape(option)+r'\s*=\s*([^;#\r\n]*)',line,re.I)
        if match:
            return match.group(1).strip().casefold()
    return None


def inspect(key: str, executable: str | Path, env=None) -> Result:
    """Read-only audit of the native enable flag; never displays auth tokens."""
    if key in MANUAL_SETUP:
        return Result(key,'manual_setup',MANUAL_SETUP[key][1])
    if key not in SUPPORTED:
        return Result(key,'unsupported','Native RetroAchievements support not verified.')
    exe=Path(executable)
    if not exe.is_file():
        return Result(key,'missing_executable','Emulator executable not found.')
    path,error=_config_choice(key,exe,env)
    if error:return error
    if not path.is_file():
        return Result(key,'disabled','Achievements file not created yet. Enable it in the emulator.',path)
    try:
        raw=path.read_bytes()
        if b'\0' in raw:
            return Result(key,'error','Configuration is not a text INI file.',path)
        text=raw.decode('utf-8-sig')
    except (UnicodeError,OSError):
        return Result(key,'error','Cannot safely read emulator configuration.',path)
    _,section,option,_=SUPPORTED[key]
    value=_setting_value(text,section,option)
    if value in ('true','yes','1','on'):
        return Result(key,'enabled','Enable flag is set. Emulator sign-in and game recognition remain unverified.',path)
    return Result(key,'disabled','Enable flag is off or missing.',path)


def enable_in_text(text: str, section: str, option: str, value: str) -> tuple[str, bool]:
    """Patch one INI field preserving comments, casing, whitespace, order and EOL."""
    newline='\r\n' if '\r\n' in text else '\n'
    lines=text.splitlines(keepends=True)
    start=None
    end=len(lines)
    for i,line in enumerate(lines):
        match=re.match(r'^\s*\[([^\]]+)\]\s*(?:[;#].*)?$',line.rstrip('\r\n'))
        if match:
            if start is not None:
                end=i
                break
            if match.group(1).lower()==section.lower():
                start=i
    if start is None:
        prefix='' if not text else ('' if text.endswith(('\r','\n')) else newline)
        return text+prefix+f'[{section}]{newline}{option} = {value}{newline}',True
    # Check the existing key without clobbering adjacent unrelated fields.
    pattern=re.compile(r'^(\s*'+re.escape(option)+r'\s*=\s*)([^;#\r\n]*?)(\s*(?:[;#].*)?)$',re.I)
    for i in range(start+1,end):
        raw=lines[i].rstrip('\r\n')
        m=pattern.match(raw)
        if m:
            if m.group(2).strip().lower()==value.lower():
                return text,False
            eol=lines[i][len(raw):]
            lines[i]=m.group(1)+value+m.group(3)+eol
            return ''.join(lines),True
    lines.insert(end, ('' if end==0 or lines[end-1].endswith(('\r','\n')) else newline)+f'{option} = {value}{newline}')
    return ''.join(lines),True


def apply_config(key: str, config_path: str | Path) -> Result:
    if key not in SUPPORTED:
        return Result(key,'unsupported','This emulator does not have verified native RetroAchievements support.')
    path=Path(config_path)
    if not path.is_file() and not (key=='dolphin' and (path.parent/'Dolphin.ini').is_file()):
        return Result(key,'config_not_found','Open and close the emulator once to create its settings.',path)
    try:
        raw=path.read_bytes() if path.is_file() else b''
        if b'\0' in raw:
            return Result(key,'error','Config is not a text INI file.',path)
        bom=b'\xef\xbb\xbf' if raw.startswith(b'\xef\xbb\xbf') else b''
        content=raw[len(bom):].decode('utf-8')
        _,section,option,value=SUPPORTED[key]
        changed,needed=enable_in_text(content,section,option,value)
        if not needed:
            return Result(key,'already_enabled','Achievements already enabled. Sign in inside the emulator.',path)
        temp=None
        try:
            with tempfile.NamedTemporaryFile(dir=path.parent, prefix='.gameshelf_ra_',delete=False) as f:
                temp=Path(f.name)
                f.write(bom+changed.encode('utf-8'))
            # Match original read/write permissions where possible.
            if path.exists(): os.chmod(temp,path.stat().st_mode)
            os.replace(temp,path)
        finally:
            if temp and temp.exists():temp.unlink()
        return Result(key,'enabled','Enabled. Sign in via the emulator’s Achievements menu.',path)
    except (OSError,UnicodeError) as exc:
        return Result(key,'error',str(exc),path)


def configure(key: str, executable: str | Path, env=None) -> Result:
    if key in MANUAL_SETUP:
        return Result(key,'manual_setup',MANUAL_SETUP[key][1])
    if key not in SUPPORTED:
        return Result(key,'unsupported','Native RetroAchievements integration is not verified for this emulator.')
    exe=Path(executable)
    if not exe.is_file():
        return Result(key,'missing_executable','Emulator executable not found.')
    cfg,error=_config_choice(key,exe,env)
    if error:return error
    result=apply_config(key,cfg)
    if result.status in ('enabled','already_enabled'):
        # File-level verification, not a claim of signed-in achievements.
        check=inspect(key,exe,env)
        if check.status!='enabled':
            return Result(key,'error','Settings write could not be verified.',cfg)
    return result


def configure_all(executables: dict[str,str], env=None) -> list[Result]:
    return [configure(key, executables.get(key,'') or '',env) for key in SUPPORTED] + [
        configure(key,executables.get(key,'') or '',env) for key in MANUAL_SETUP]


def inspect_all(executables: dict[str,str], env=None) -> list[Result]:
    return [inspect(key,executables.get(key,'') or '',env) for key in (*SUPPORTED,*MANUAL_SETUP)]
