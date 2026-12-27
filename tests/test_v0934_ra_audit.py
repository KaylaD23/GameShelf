"""v0.9.36 regression tests for real RA source settings and audit safety."""
from pathlib import Path
from retro_achievements import SUPPORTED, MANUAL_SETUP, configure, configure_all, inspect, inspect_all


def _env(tmp):
    return {'USERPROFILE': str(tmp/'isolated'), 'APPDATA': str(tmp/'isolated'/'roaming'), 'LOCALAPPDATA': str(tmp/'isolated'/'local')}


def test_flycast_enable_existing_native_config_only(tmp_path):
    exe=tmp_path/'flycast.exe'
    exe.write_bytes(b'MZ')
    cfg=tmp_path/'emu.cfg'
    cfg.write_text('[achievements]\nEnabled = false\nUserName = player\nToken = SECRET_TOKEN\n[video]\nFullscreen = true\n')
    before=inspect('flycast', exe, _env(tmp_path))
    assert before.status=='disabled'
    result=configure('flycast',exe,_env(tmp_path))
    assert result.status=='enabled'
    assert result.config_path==cfg
    assert inspect('flycast',exe,_env(tmp_path)).status=='enabled'
    content=cfg.read_text()
    assert 'Enabled = true' in content
    assert 'Token = SECRET_TOKEN' in content
    assert 'Fullscreen = true' in content
    assert configure('flycast',exe,_env(tmp_path)).status=='already_enabled'


def test_luna_manual_not_confused_with_plain_project64(tmp_path):
    assert 'luna_project64' in MANUAL_SETUP
    assert 'luna_project64' not in SUPPORTED
    assert configure('luna_project64',tmp_path/'Project64.exe').status=='manual_setup'
    assert inspect('luna_project64',tmp_path/'Project64.exe').status=='manual_setup'
    assert configure('project64',tmp_path/'Project64.exe').status=='unsupported'


def test_ambiguous_profiles_do_not_modify_either(tmp_path):
    exe=tmp_path/'duckstation.exe';exe.write_bytes(b'MZ')
    a=tmp_path/'settings.ini'
    b=tmp_path/'isolated'/'Documents'/'DuckStation'/'settings.ini'
    b.parent.mkdir(parents=True)
    original='[Cheevos]\nEnabled = false\nToken = SECRET\n'
    a.write_text(original); b.write_text(original)
    result=configure('duckstation',exe,_env(tmp_path))
    assert result.status=='ambiguous_config'
    assert inspect('duckstation',exe,_env(tmp_path)).status=='ambiguous_config'
    assert a.read_text()==original and b.read_text()==original


def test_read_only_status_checks_not_touch_files(tmp_path):
    exe=tmp_path/'PCSX2.exe';exe.write_bytes(b'MZ')
    cfg=tmp_path/'inis'/'PCSX2.ini'
    cfg.parent.mkdir()
    cfg.write_text('[Achievements]\nEnabled = true\nUsername = sensitive\n')
    initial=cfg.read_bytes()
    result=inspect('pcsx2',exe,_env(tmp_path))
    assert result.status=='enabled'
    assert 'sensitive' not in result.message
    assert cfg.read_bytes()==initial


def test_missing_flycast_config_not_created(tmp_path):
    exe=tmp_path/'flycast.exe';exe.write_bytes(b'MZ')
    result=configure('flycast',exe,_env(tmp_path))
    assert result.status=='config_not_found'
    assert set(p.name for p in tmp_path.iterdir())=={'flycast.exe'}


def test_bulk_reports_supported_manual_and_missing(tmp_path):
    results=configure_all({},_env(tmp_path))
    assert set(r.key for r in results)==set(SUPPORTED)|set(MANUAL_SETUP)
    assert len(results)==6
    statuses=inspect_all({},_env(tmp_path))
    assert len(statuses)==6
    assert next(r for r in statuses if r.key=='luna_project64').status=='manual_setup'
