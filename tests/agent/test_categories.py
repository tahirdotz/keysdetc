import pytest

from keysdetc.agent.categories import Categorizer
from keysdetc.common.zones import CATEGORIES

C = Categorizer.load()


@pytest.mark.parametrize("proc,title,expected", [
    ("Code.exe", "main.py - project - Visual Studio Code", "code_db"),
    ("MySQLWorkbench.exe", "MySQL Workbench", "code_db"),
    ("Ssms.exe", "SQLQuery1.sql", "code_db"),
    ("chrome.exe", "ChatGPT - Google Chrome", "ai_chat"),
    ("msedge.exe", "Claude - Microsoft Edge", "ai_chat"),
    ("firefox.exe", "DeepSeek - Mozilla Firefox", "ai_chat"),
    ("chrome.exe", "WhatsApp - Google Chrome", "messaging"),
    ("ms-teams.exe", "Chat | Microsoft Teams", "messaging"),
    ("WINWORD.EXE", "Document1 - Word", "office"),
    ("EXCEL.EXE", "Book1 - Excel", "office"),
    ("iexplore.exe", "Core Banking System - Internet Explorer", "cbs"),
    ("msedge.exe", "Core Banking - Teller", "cbs"),
    ("chrome.exe", "Prothom Alo - Google Chrome", "browser_other"),
    ("iexplore.exe", "Intranet", "browser_other"),
    ("SomeNewTool.exe", "whatever", "other"),          # unknown apps still work
    ("", "", "other"),
])
def test_rules(proc, title, expected):
    cat, excluded = C.classify(proc, title)
    assert (cat, excluded) == (expected, False)


def test_at_least_five_apps_across_four_categories():
    apps = [("Code.exe", "x"), ("chrome.exe", "ChatGPT"), ("WhatsApp.exe", ""), ("WINWORD.EXE", ""),
            ("iexplore.exe", "Core Banking"), ("notepad.exe", "")]
    assert len({C.classify(p, t)[0] for p, t in apps}) >= 4


def test_password_managers_and_login_pages_are_excluded():
    assert C.classify("KeePass.exe", "db.kdbx")[1] is True
    assert C.classify("chrome.exe", "Sign in - Google Accounts")[1] is True
    assert C.classify("iexplore.exe", "Core Banking - Login")[1] is True
    assert C.classify("chrome.exe", "Blogging tips")[1] is False       # 'log in' needs a word boundary


def test_unknown_category_in_yaml_is_rejected():
    with pytest.raises(ValueError):
        Categorizer({"rules": [{"category": "games", "processes": ["x.exe"]}]})


def test_every_category_is_reachable_or_default():
    used = {r.category for r in C.rules} | {"other"}
    assert used == set(CATEGORIES)
