"""No real Weixin interaction: all UIA providers and buttons are test doubles."""
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest

from wxauto4 import diagnostics as diag
from wxauto4.exceptions import WxautoUINotFoundError
from wxauto4.moment import Moment, MomentActionMenu, MomentList
from wxauto4.param import WxResponse
from wxauto4.ui import main


def node(cls='', kind='PaneControl', children=(), aid='', hidden=False):
    return NS(ClassName=cls, AutomationId=aid, ControlTypeName=kind, IsOffscreen=hidden,
              GetChildren=Mock(return_value=list(children)))


@pytest.fixture
def windows(monkeypatch):
    controls = {}
    monkeypatch.setattr(diag.win32gui, 'EnumWindows', lambda cb, arg: [cb(i, arg) for i in controls])
    monkeypatch.setattr(diag.win32gui, 'GetClassName', lambda h: 'Qt51514QWindowIcon')
    monkeypatch.setattr(diag.win32gui, 'IsWindowVisible', lambda h: True)
    monkeypatch.setattr(diag, 'GetPathByHwnd', lambda h: 'Weixin.exe')
    monkeypatch.setattr(diag, 'GetVersionByPath', lambda path: '4.2.1.11')
    monkeypatch.setattr(diag.uia, 'ControlFromHandle', controls.get)
    return controls


def test_render_host_is_not_a_main_window(windows, monkeypatch):
    windows[1] = node('Qt51514QWindowIcon', children=[node('MMUIRenderSubWindowHW')])
    setup = Mock()
    monkeypatch.setattr(main.WeChatMainWnd, '_setup_ui', setup)
    assert diag.probe_windows()[0].status == 'render_host'
    with pytest.raises(WxautoUINotFoundError, match='4.2.1.11'):
        main.WeChatMainWnd(hwnd=1)
    setup.assert_not_called()


@pytest.mark.parametrize('wrapped', [False, True])
def test_main_and_login(windows, wrapped):
    windows[1] = node('mmui::LoginWindow')
    root = node('mmui::MainWindow')
    windows[2] = node('Qt51514QWindowIcon', children=[root]) if wrapped else root
    assert diag.select_main().root is root
    with pytest.raises(WxautoUINotFoundError, match='登录'):
        diag.select_main(1)
    with pytest.raises(WxautoUINotFoundError):
        diag.select_main(3)


def test_version_directory_uses_exe_not_first_folder(tmp_path, monkeypatch):
    (tmp_path / '4.2.0.13').mkdir()
    active = tmp_path / '4.2.1.11'
    active.mkdir()
    api = NS(_get_wx_path=lambda: str(tmp_path / 'Weixin.exe'))
    monkeypatch.setattr(main, 'GetVersionByPath', lambda path: '4.2.1.11')
    assert main.WeChatMainWnd._get_wx_dir(api) == str(active)
    monkeypatch.setattr(main, 'GetVersionByPath', lambda path: None)
    assert main.WeChatMainWnd._get_wx_dir(api) is None


def test_closed_mode_skips_chat_rows_and_stale_cache():
    chats = node('mmui::ChatSessionList', 'ListControl', [node(kind='ListItemControl') for _ in range(5)])
    wx = NS(_api=NS(control=node(children=[chats])), SwitchToMoments=Mock())
    moment = Moment(wx)
    moment._list = Mock()
    assert moment.GetMoments(open_if_needed=False) == []
    wx.SwitchToMoments.assert_not_called()
    chats.GetChildren.assert_not_called()
    moment._list.get_items.assert_not_called()


@pytest.mark.parametrize('hidden', [False, True])
def test_existing_timeline_only(hidden):
    row = NS(ControlTypeName='ListItemControl', Name='fixture')
    timeline = node('', 'ListControl', [row], aid='moments_list', hidden=hidden)
    wx = NS(_api=NS(control=node(children=[timeline])), SwitchToMoments=Mock())
    result = Moment(wx).GetMoments(open_if_needed=False)
    assert len(result) == (0 if hidden else 1)
    wx.SwitchToMoments.assert_not_called()
    if hidden:
        timeline.GetChildren.assert_not_called()


def test_failed_navigation_stops_before_list_search(monkeypatch):
    wx = NS(_api=NS(), SwitchToMoments=lambda: WxResponse.failure('unavailable'))
    locate = Mock()
    monkeypatch.setattr(MomentList, '_locate_list', locate)
    assert Moment(wx).GetMoments() == []
    locate.assert_not_called()


@pytest.mark.parametrize(('label', 'cancel', 'clicked'), [
    ('赞', True, False), ('取消', True, False), ('取消赞', False, False),
    ('取消点赞', True, True), ('赞', False, True), ('Unlike', True, True), ('Like', False, True),
])
def test_action_direction(label, cancel, clicked):
    button = NS(ControlTypeName='ButtonControl', Name=label, Click=Mock())
    menu = object.__new__(MomentActionMenu)
    menu.control = node(children=[button])
    assert bool(menu.like(cancel=cancel)) is clicked
    assert button.Click.call_count == int(clicked)


@pytest.mark.parametrize('labels', [['头像'], ['更多', '更多操作'], []])
def test_no_guessed_menu_or_right_click(labels):
    wx = NS(_api=NS())
    children = [NS(ControlTypeName='ButtonControl', Name=label, Click=Mock()) for label in labels]
    row = node(children=children)
    row.RightClick = Mock()
    item = NS(root=wx._api, control=row)
    assert not Moment(wx).Like(item)
    row.RightClick.assert_not_called()
    for child in children:
        child.Click.assert_not_called()


def test_no_ui_when_client_missing(windows):
    assert diag.probe_windows() == []
    with pytest.raises(WxautoUINotFoundError):
        diag.select_main()


def test_no_misattribution_to_another_qt_client(windows, monkeypatch):
    windows[1] = node('mmui::MainWindow')
    monkeypatch.setattr(diag, 'GetPathByHwnd', lambda h: 'Other.exe')
    assert diag.probe_windows() == []
