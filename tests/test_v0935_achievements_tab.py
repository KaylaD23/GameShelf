"""RetroAchievements integration: read-only web API, platforms, auth and GUI wiring."""
from __future__ import annotations
import ast
import io
import json
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlparse

import pytest

from achievements_api import (
    RetroAchievementsClient, AchievementsError, parse_games, parse_details,
    platform_options, platform_totals, badge_url, image_url,
)
import ra_account

ROOT = Path(__file__).resolve().parents[1]
MAIN = (ROOT/'main.py').read_text(encoding='utf-8')
UPDATER = (ROOT.parent/'update_existing_gameshelf.py').read_text(encoding='utf-8')
SECRET = 'a' * 32


def make_progress(ids, total=None):
    items = [dict(GameID=i, Title=f'Game {i}', ConsoleID=(12 if i%2 else 21),
                  ConsoleName=('PlayStation' if i%2 else 'PlayStation 2'),
                  MaxPossible=20, NumAwarded=10, NumAwardedHardcore=8,
                  ImageIcon='/Images/00001.png') for i in ids]
    return dict(Count=len(items), Total=len(items) if total is None else total, Results=items)


class FakeResponse:
    def __init__(self, body):
        self.body=json.dumps(body).encode()
        self.headers={'Content-Length':str(len(self.body))}
    def __enter__(self):return self
    def __exit__(self,*args):return False
    def read(self,maximum):return self.body[:maximum]


def test_user_completion_paginates_and_keeps_platforms_separate():
    history=[]
    def opener(request,timeout):
        params=parse_qs(urlparse(request.full_url).query)
        assert params['y']==[SECRET]
        assert params['u']==['a & b']
        assert params['c']==['500']
        offset=int(params['o'][0]); history.append(offset)
        entries=list(range(offset+1,min(502, offset+501)))
        return FakeResponse(make_progress(entries,total=501))
    progress=[]
    client=RetroAchievementsClient('a & b',SECRET,opener=opener)
    games=client.completion(lambda current,total:progress.append((current,total)))
    assert len(games)==501
    assert history==[0,500]
    assert progress==[(500,501),(501,501)]
    assert platform_options(games)==[('PlayStation 1 (PS1)',12),('PlayStation 2 (PS2)',21)]
    assert platform_totals([g for g in games if g.console_id==12])==(2510,2008,5020)


def test_parse_details_handles_locked_softcore_and_hardcore():
    data={'ID':42,'Title':'My Game','ConsoleID':21,'NumAwardedToUser':2,
          'NumAwardedToUserHardcore':1,
          'Achievements':{
              '15':dict(ID=15,Title='Unlocked',Description='Win once',Points=10,
                        DateEarned='2026-10-01 12:00:00',DisplayOrder=2,BadgeName='0011'),
              '14':dict(ID=14,Title='Hardcore',Points=5,DateEarned='2026-10-01',
                        DateEarnedHardcore='2026-10-03',DisplayOrder=1,BadgeName='0022'),
              '16':dict(ID=16,Title='Locked',Points=2,DisplayOrder=3,BadgeName='0033')
          }}
    details=parse_details(data)
    assert details.game_id==42
    assert details.hardcore==1
    assert [a.status for a in details.achievements]==['Hardcore','Unlocked','Locked']
    assert details.achievements[0].earned_date=='2026-10-03'
    assert details.achievements[2].earned_date==''


def test_api_get_game_details_uses_official_user_scoped_endpoint():
    seen=[]
    def opener(request,timeout):
        parsed=urlparse(request.full_url)
        seen.append((parsed.path,parse_qs(parsed.query)))
        return FakeResponse({'ID':42,'Title':'Game','ConsoleID':12,
                             'Achievements':{},'NumAwardedToUser':0})
    client=RetroAchievementsClient('Player',SECRET,opener=opener)
    assert client.game(42).game_id==42
    assert seen[0][0]=='/API/API_GetGameInfoAndUserProgress.php'
    assert seen[0][1]['g']==['42']
    with pytest.raises(AchievementsError):client.game(-5)
    with pytest.raises(AchievementsError):client._get('https://evil.example/steal')


def test_invalid_credential_and_http_errors_do_not_leak_key():
    def forbidden(request,timeout):
        raise HTTPError(request.full_url,403,'Forbidden',None,None)
    client=RetroAchievementsClient('Player',SECRET,opener=forbidden)
    with pytest.raises(AchievementsError) as raised:
        client.completion()
    assert SECRET not in str(raised.value)
    assert 'denied' in str(raised.value)
    def throttled(request,timeout):
        raise HTTPError(request.full_url,429,'Rate limit',None,None)
    with pytest.raises(AchievementsError,match='rate limit'):
        RetroAchievementsClient('Player',SECRET,opener=throttled).completion()
    with pytest.raises(AchievementsError,match='valid'):
        RetroAchievementsClient('Player','invalid')


def test_network_and_malformed_responses_fail_safely():
    def offline(request,timeout):raise URLError('DNS failed')
    with pytest.raises(AchievementsError,match='Cannot reach'):
        RetroAchievementsClient('Player',SECRET,opener=offline).completion()
    assert parse_games({'Results':[], 'Total':0})==([],0)
    with pytest.raises(AchievementsError):parse_games({'wrong':'shape'})
    with pytest.raises(AchievementsError):parse_details({'ID':1})
    def incomplete(request,timeout):return FakeResponse({'Count':0,'Total':100,'Results':[]})
    with pytest.raises(AchievementsError,match='incomplete'):
        RetroAchievementsClient('Player',SECRET,opener=incomplete).completion()
    def mismatch(request,timeout):return FakeResponse({'ID':5,'Achievements':{}})
    with pytest.raises(AchievementsError,match='different game'):
        RetroAchievementsClient('Player',SECRET,opener=mismatch).game(42)


def test_badge_and_icon_urls_are_anchored_and_https():
    assert badge_url('123')=='https://media.retroachievements.org/Badge/123.png'
    assert badge_url('123', earned=False).endswith('123_lock.png')
    assert image_url('/Images/074560.png')=='https://retroachievements.org/Images/074560.png'
    assert image_url('https://evil.example/f.png')==''
    assert badge_url('../f')==''
    assert image_url('//evil.com/img.png')==''


def test_ra_key_uses_distinct_secure_vault_entry(monkeypatch):
    recorded={}
    monkeypatch.setattr(ra_account,'_on_windows',lambda:True)
    monkeypatch.setattr(ra_account,'_write_windows',lambda key,target:recorded.update(key=key,target=target))
    monkeypatch.setattr(ra_account,'_read_windows',lambda target:recorded.get('key',''))
    monkeypatch.setattr(ra_account,'_delete_windows',lambda target:recorded.clear())
    ra_account.save_key(SECRET)
    assert recorded['target']=='GameShelf/RetroAchievements Web API Key'
    assert ra_account.load_key()==SECRET
    ra_account.forget_key()
    assert ra_account.load_key()==''


def test_desktop_and_big_picture_achievements_pages_are_built_in():
    tree=ast.parse(MAIN)
    methods={n.name:ast.get_source_segment(MAIN,n) for n in ast.walk(tree) if isinstance(n,ast.FunctionDef)}
    assert 'AchievementsPanel(self.settings,self.desktop_pages)' in methods['make_desktop']
    assert "('🏆  Achievements','achievements')" in methods['make_desktop']
    assert 'AchievementsPanel(self.settings,self.big_pages)' in methods['make_big']
    assert 'self.achievements_panel.activate()' in methods['change_filter']
    assert 'self.big_achievements_panel.cycle_platform(1)' in methods['poll']
    assert 'if self.sessions:' in methods['poll']
    ui=(ROOT/'achievements_ui.py').read_text(encoding='utf-8')
    assert 'QThreadPool.globalInstance().start(task)' in ui
    assert 'self.details_cache' in ui
    assert 'self.key.setEchoMode(QLineEdit.EchoMode.Password)' in ui
    assert 'self.achievements.setRowCount(len(visible))' in ui


def test_packaged_update_includes_every_new_module():
    assert 'RELEASE = "0.9.40"' in UPDATER
    for name in ('achievements_api.py','ra_account.py','achievements_ui.py','CHANGELOG.md'):
        assert '"'+name+'"' in UPDATER
    assert (ROOT/'VERSION.txt').read_text(encoding='utf-8').strip()=='0.9.40'
    assert (ROOT/'version_info.py').is_file()


def test_official_console_catalogue_includes_unplayed_frontend_platforms():
    catalog=[(12,'PlayStation'),(21,'PlayStation 2'),(41,'PlayStation Portable'),
             (2,'Nintendo 64'),(40,'Dreamcast'),(9999,'Events')]
    rows=platform_options([],catalog)
    assert ('PlayStation 1 (PS1)',12) in rows
    assert ('PlayStation 2 (PS2)',21) in rows
    assert ('PlayStation Portable (PSP)',41) in rows
    assert ('Sega Dreamcast',40) in rows
    assert not any(sid==9999 for _,sid in rows)


def test_official_console_ids_endpoint_is_pageless_and_authenticated():
    def opener(request,timeout):
        params=parse_qs(urlparse(request.full_url).query)
        assert request.full_url.startswith('https://retroachievements.org/API/API_GetConsoleIDs.php?')
        assert params['a']==['1'] and params['g']==['1']
        return FakeResponse([{'ID':12,'Name':'PlayStation'},{'ID':21,'Name':'PlayStation 2'}])
    assert RetroAchievementsClient('Player',SECRET,opener=opener).systems()==[(12,'PlayStation'),(21,'PlayStation 2')]
