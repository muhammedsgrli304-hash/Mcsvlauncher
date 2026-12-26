"""Mcsv Launcher 2.0: Vanilla + Fabric (1.8.9 Legacy Fabric), моды с Modrinth.
Зависимости: minecraft-launcher-lib, PySide6 (requests ставится вместе с minecraft-launcher-lib)."""
import sys, os, json, uuid, hashlib, shutil, subprocess, traceback, re, zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import requests
import minecraft_launcher_lib as mll
from PySide6.QtCore import Qt, QThread, QTimer, Signal, QSize, QRect, QPoint
from PySide6.QtGui import QIcon, QPixmap, QPainter, QPen, QColor, QFont, QPolygon
from PySide6.QtWidgets import (QApplication, QWidget, QFrame, QHBoxLayout, QVBoxLayout, QGridLayout, QStackedWidget,
                               QPushButton, QToolButton, QLabel, QLineEdit, QComboBox, QProgressBar, QListWidget,
                               QListWidgetItem, QSlider, QCheckBox, QButtonGroup, QMessageBox, QScrollArea)

ROOT = Path(os.environ.get("APPDATA", str(Path.home()))) / ".mcsv"
VERS = ROOT / "versions"
ICONS = ROOT / "icons"          # кеш значков с Modrinth
CFG, LOG = ROOT / "config.json", ROOT / "launcher.log"
FAV = ["1.8.9", "1.16.5", "1.21.1", "1.21.11"]
FILTERS = {"Избранные": None, "Релизы": "release", "Снапшоты": "snapshot", "Старые бета": "old_beta", "Старые альфа": "old_alpha"}
TYPE_RU = {"release": "релиз", "snapshot": "снапшот", "old_beta": "бета", "old_alpha": "альфа"}
LOADER_RU = {"vanilla": "Vanilla", "fabric": "Fabric"}
FABRIC_META, LEGACY_META = "https://meta.fabricmc.net/v2/versions/loader/", "https://meta.legacyfabric.net/v2/versions/loader/"
MR = "https://api.modrinth.com/v2"
UA = {"User-Agent": "Mcsv-Launcher/2.0 (minecraft launcher)"}

# ---- Визуал Mcsv: вставь сюда публичную ссылку Dropbox на jar (Поделиться -> Любой, у кого есть ссылка) ----
VISUAL_URL = "https://www.dropbox.com/scl/fi/9tnf78hq4uant5uies3d4/mcsvvisual.jar?rlkey=g7tn859yq7056ozzwi49usphx&st=ticlfh19&dl=1"
VISUAL_MC = "1.21.11"
VISUAL_FILE = "mcsv-visual.jar"     # под этим именем файл лежит в папке mods
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
OK_MARK = ".mcsv_ok"

BASE = {"bg": "#0f1b11", "panel": "#1a2b1d", "panel2": "#243a27", "acc": "#6fc42a", "acc_lo": "#3b7d15", "acc_hi": "#a4ee62",
        "h1": "#bff58a", "h2": "#86d84a", "h3": "#4a9120", "on": "#10270a", "muted": "#9db896", "text": "#e9f6de",
        "dt": "#4b5c47", "db": "#2d3c2f", "d2": "#7b8d77"}
_K = list(BASE)
def _th(*v):
    return dict(zip(_K, v))
THEMES = {
    "Зелёный": dict(BASE),
    "Красный": _th("#1b0f10", "#2b1a1b", "#3a2426", "#d9382b", "#8f1f16", "#ff7a6b", "#ff9a8c", "#e8554a", "#a82a20", "#2a0603", "#b89a98", "#f6e4e1", "#5c4745", "#3c2d2e", "#8d7775"),
    "Синий": _th("#0e1520", "#172234", "#21304a", "#3b8fe8", "#1f5ca8", "#7ab8ff", "#a5d0ff", "#5aa5f0", "#2a6fc0", "#06192e", "#96a8bf", "#e1ecf8", "#44556b", "#28344a", "#778aa4"),
    "Оранжевый": _th("#1c130b", "#2c2014", "#3d2d1b", "#f08a1c", "#a85a0a", "#ffb866", "#ffcf94", "#f7a040", "#bf6b10", "#2e1700", "#bfa88e", "#f8ead9", "#6a573f", "#3a2e20", "#8f7c62"),
    "Фиолетовый": _th("#16101f", "#231a33", "#31244a", "#9b5de5", "#6a35b0", "#c79bff", "#dbbcff", "#ac75ee", "#7a42c4", "#170a2b", "#aa9cc0", "#eee4fa", "#51456a", "#30263f", "#867a9c"),
}
T = dict(BASE)


def res(p):
    return os.path.join(getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__))), p)


def log(msg):
    try:
        ROOT.mkdir(parents=True, exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(str(msg) + "\n")
    except Exception:
        pass


def friendly(e):
    log(traceback.format_exc())
    m = f"{type(e).__name__}: {e}"
    if re.search(r"Connection|Max retries|getaddrinfo|Name or service|timed out|Timeout|SSL", m, re.I):
        return "Нет соединения с интернетом. Проверьте сеть и повторите."
    if isinstance(e, PermissionError):
        return "Нет доступа к файлам игры. Закройте Minecraft и повторите."
    if getattr(e, "errno", None) == 28:
        return "Не хватает места на диске."
    if "VersionNotFound" in type(e).__name__:
        return "Такой версии нет в списке Mojang."
    if isinstance(e, RuntimeError):
        return str(e)
    return f"Ошибка: {e}. Подробности: {LOG}"


def load_cfg():
    d = {"nick": "Steve", "version": "1.21.1", "loader": "vanilla", "ram": 4, "hide": True, "visual": False, "java": "javaw", "theme": "Зелёный", "visual_size": 0}
    try:
        d.update(json.loads(CFG.read_text(encoding="utf-8")))
    except Exception:
        pass
    return d


def pick_java(cmd0, choice):
    """Подменяет java.exe <-> javaw.exe рядом с найденной Java (или ищет в PATH)."""
    p = Path(cmd0)
    if p.name.lower() in ("java.exe", "javaw.exe"):
        c = p.with_name(choice + ".exe")
        return str(c) if c.exists() else cmd0
    if p.name.lower() in ("java", "javaw"):
        return shutil.which(choice) or cmd0
    return cmd0


def offline_uuid(name):
    return str(uuid.UUID(bytes=hashlib.md5(("OfflinePlayer:" + name).encode("utf-8")).digest(), version=3))


def open_folder(p):
    Path(p).mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        os.startfile(str(p))
    else:
        subprocess.Popen(["xdg-open", str(p)])


# ---------- версии ----------
def vid(loader, mc):
    """Id установленной версии (для Fabric — fabric-loader-X-mc) или None."""
    if loader == "vanilla":
        return mc if (VERS / mc / OK_MARK).exists() else None
    c = sorted(d.name for d in VERS.glob("fabric-loader-*") if d.name.endswith("-" + mc) and (d / OK_MARK).exists())
    return c[-1] if c else None


def inst_dir(loader, mc):
    return ROOT / "instances" / (mc if loader == "vanilla" else mc + "-fabric")


def vjson(v):
    return json.loads((VERS / v / f"{v}.json").read_text(encoding="utf-8"))


def legacy_java(v):
    """Старые версии без javaVersion в JSON получают Java 8 от Mojang (jre-legacy)."""
    try:
        d = vjson(v)
        if "inheritsFrom" in d:
            d = {**vjson(d["inheritsFrom"]), **d}
        return "javaVersion" not in d
    except Exception:
        return False


def install_fabric(mc, cb):
    base = LEGACY_META if mc == "1.8.9" else FABRIC_META   # для 1.8.9 официального Fabric нет — Legacy Fabric
    r = requests.get(base + mc, headers=UA, timeout=30)
    r.raise_for_status()
    lst = r.json()
    if not lst:
        raise RuntimeError(f"Fabric пока недоступен для {mc}")
    loader = next((x for x in lst if x["loader"].get("stable")), lst[0])["loader"]["version"]
    r = requests.get(f"{base}{mc}/{loader}/profile/json", headers=UA, timeout=30)
    r.raise_for_status()
    prof = r.json()
    fid = prof["id"]
    (VERS / fid).mkdir(parents=True, exist_ok=True)
    (VERS / fid / f"{fid}.json").write_text(json.dumps(prof), encoding="utf-8")
    mll.install.install_minecraft_version(fid, str(ROOT), callback=cb)
    return fid


# ---------- моды (Modrinth) ----------
def mget(path, **params):
    r = requests.get(MR + path, params=params, headers=UA, timeout=30)
    r.raise_for_status()
    return r.json()


def mods_dir(mc):
    return inst_dir("fabric", mc) / "mods"


def read_man(mc):
    try:
        return json.loads((inst_dir("fabric", mc) / "mods.json").read_text(encoding="utf-8"))
    except Exception:
        return {}


def write_man(mc, m):
    inst_dir("fabric", mc).mkdir(parents=True, exist_ok=True)
    (inst_dir("fabric", mc) / "mods.json").write_text(json.dumps(m), encoding="utf-8")


def install_mod(mc, ref, seen):
    if ref in seen:
        return
    seen.add(ref)
    vs = mget(f"/project/{ref}/version", game_versions=json.dumps([mc]), loaders=json.dumps(["fabric"]))
    if not vs:
        raise RuntimeError(f"Для {mc} нет подходящего файла этого мода")
    v = vs[0]
    if v["project_id"] in read_man(mc):
        return
    for d in v.get("dependencies", []):
        if d.get("dependency_type") == "required" and d.get("project_id"):
            install_mod(mc, d["project_id"], seen)
    f = next((x for x in v["files"] if x.get("primary")), v["files"][0])
    dest = mods_dir(mc) / f["filename"]
    dest.parent.mkdir(parents=True, exist_ok=True)
    with requests.get(f["url"], headers=UA, stream=True, timeout=60) as r:
        r.raise_for_status()
        with open(str(dest) + ".part", "wb") as o:
            for ch in r.iter_content(65536):
                o.write(ch)
    os.replace(str(dest) + ".part", dest)
    m = read_man(mc)
    m[v["project_id"]] = {"file": f["filename"]}
    write_man(mc, m)


def remove_mod(mc, pid):
    m = read_man(mc)
    if pid in m:
        try:
            (mods_dir(mc) / m[pid]["file"]).unlink()
        except FileNotFoundError:
            pass
        del m[pid]
        write_man(mc, m)


def packs_file(mc):
    return inst_dir("fabric", mc) / "packs.json"


def read_packs(mc):
    try:
        return json.loads(packs_file(mc).read_text(encoding="utf-8"))
    except Exception:
        return {}


def write_packs(mc, m):
    inst_dir("fabric", mc).mkdir(parents=True, exist_ok=True)
    packs_file(mc).write_text(json.dumps(m), encoding="utf-8")


def pack_dirs(mc, kind):
    sub = "shaderpacks" if kind == "shader" else "resourcepacks"
    ds = [inst_dir("fabric", mc) / sub]
    if kind == "resourcepack":          # ресурспак кладём и в Vanilla-папку этой версии
        ds.append(inst_dir("vanilla", mc) / sub)
    return ds


def install_pack(mc, kind, ref):
    p = {"game_versions": json.dumps([mc])}
    if kind == "shader":
        p["loaders"] = json.dumps(["iris"])
    vs = mget(f"/project/{ref}/version", **p)
    if not vs:
        raise RuntimeError(f"Для {mc} нет подходящего файла")
    v = vs[0]
    f = next((x for x in v["files"] if x.get("primary")), v["files"][0])
    dirs = pack_dirs(mc, kind)
    first = dirs[0] / f["filename"]
    first.parent.mkdir(parents=True, exist_ok=True)
    with requests.get(f["url"], headers=UA, stream=True, timeout=60) as r:
        r.raise_for_status()
        with open(str(first) + ".part", "wb") as o:
            for ch in r.iter_content(65536):
                o.write(ch)
    os.replace(str(first) + ".part", first)
    for d in dirs[1:]:
        d.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(first, d / f["filename"])
    m = read_packs(mc)
    m[v["project_id"]] = {"file": f["filename"], "kind": kind}
    write_packs(mc, m)


def remove_pack(mc, pid):
    m = read_packs(mc)
    e = m.get(pid)
    if e:
        for d in pack_dirs(mc, e["kind"]):
            try:
                (d / e["file"]).unlink()
            except FileNotFoundError:
                pass
        del m[pid]
        write_packs(mc, m)


def iris_installed(mc):
    return any(re.match(r"iris[-_ ]", e.get("file", "").lower()) for e in read_man(mc).values())

# ---------- датапаки (Modrinth) ----------
def list_worlds():
    """Все миры из папок instances/*/saves (Vanilla и Fabric), новые сверху. Версия мира = версия сборки."""
    out = []
    for inst in (ROOT / "instances").glob("*"):
        sv = inst / "saves"
        if not sv.is_dir():
            continue
        fab = inst.name.endswith("-fabric")
        mc = inst.name[:-7] if fab else inst.name
        for w in sv.iterdir():
            lv = w / "level.dat"
            if w.is_dir() and lv.exists():
                out.append({"inst": inst.name, "mc": mc, "loader": "fabric" if fab else "vanilla", "name": w.name, "t": lv.stat().st_mtime})
    return sorted(out, key=lambda x: -x["t"])


def dp_supported(mc):
    """Датапаки появились в 1.13 (в 1.8.9 их нет)."""
    m = re.match(r"1\.(\d+)", mc)
    return int(m.group(1)) >= 13 if m else mc[:1].isdigit()


def dp_dir(inst, world):
    return ROOT / "instances" / inst / "saves" / world / "datapacks"


def dp_man_file(inst):
    return ROOT / "instances" / inst / "datapacks.json"


def read_dp(inst, world):
    """Установленные в мир датапаки {project_id: {file}}; файлы, удалённые вручную, не считаются."""
    try:
        raw = json.loads(dp_man_file(inst).read_text(encoding="utf-8")).get(world, {})
    except Exception:
        return {}
    d = dp_dir(inst, world)
    return {k: e for k, e in raw.items() if (d / e["file"]).exists()}


def write_dp(inst, world, entries):
    try:
        allm = json.loads(dp_man_file(inst).read_text(encoding="utf-8"))
    except Exception:
        allm = {}
    allm[world] = entries
    dp_man_file(inst).write_text(json.dumps(allm), encoding="utf-8")


def install_datapack(inst, mc, world, ref, seen):
    if ref in seen:
        return
    seen.add(ref)
    gv = {"game_versions": json.dumps([mc])}
    vs = mget(f"/project/{ref}/version", loaders=json.dumps(["datapack"]), **gv) or mget(f"/project/{ref}/version", **gv)
    if not vs:
        raise RuntimeError(f"Для {mc} нет подходящего файла этого датапака")
    v = vs[0]
    if v["project_id"] in read_dp(inst, world):
        return
    for d in v.get("dependencies", []):
        if d.get("dependency_type") == "required" and d.get("project_id"):
            try:
                install_datapack(inst, mc, world, d["project_id"], seen)
            except Exception as e:
                log(f"datapack dependency: {e}")
    files = [x for x in v["files"] if x["filename"].lower().endswith(".zip")]
    if not files:
        raise RuntimeError("У этого проекта нет zip-датапака (возможно, это мод). Выберите другой.")
    f = next((x for x in files if x.get("primary")), files[0])
    dest = dp_dir(inst, world) / f["filename"]
    dest.parent.mkdir(parents=True, exist_ok=True)
    with requests.get(f["url"], headers=UA, stream=True, timeout=60) as r:
        r.raise_for_status()
        with open(str(dest) + ".part", "wb") as o:
            for ch in r.iter_content(65536):
                o.write(ch)
    os.replace(str(dest) + ".part", dest)
    m = read_dp(inst, world)
    m[v["project_id"]] = {"file": f["filename"]}
    write_dp(inst, world, m)


def remove_datapack(inst, world, pid):
    m = read_dp(inst, world)
    e = m.pop(pid, None)
    if e:
        try:
            (dp_dir(inst, world) / e["file"]).unlink()
        except FileNotFoundError:
            pass
        write_dp(inst, world, m)


def tile_pix(h, on, label):
    """Значок с Modrinth (из кеша) в рамке; пока значок не скачан или его нет — рисуем jar/zip."""
    path = ICONS / h["project_id"]
    src = QPixmap(str(path)) if path.exists() else QPixmap()
    if src.isNull():
        return jar_icon("on" if on else "", label)
    pm = QPixmap(90, 110)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    dark = QColor("#1d0a12")
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(T["acc"] if on else "#1d0a12"))
    p.drawRect(0, 0, 90, 90)
    p.setBrush(QColor(T["panel2"]))
    p.drawRect(4, 4, 82, 82)
    sc = src.scaled(82, 82, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    p.drawPixmap(4 + (82 - sc.width()) // 2, 4 + (82 - sc.height()) // 2, sc)
    p.setPen(QPen(dark, 3))
    p.setBrush(QColor(T["acc_lo"] if on else "#8a5a2b"))
    p.drawRect(1, 90, 88, 18)
    p.setFont(QFont("Consolas", 10, QFont.Bold))
    p.setPen(QColor("#fff3c8"))
    p.drawText(QRect(1, 90, 88, 18), Qt.AlignCenter, label)
    if on:
        p.setPen(QPen(dark, 3))
        p.setBrush(QColor(T["acc"]))
        p.drawRect(62, 4, 24, 24)
        p.setFont(QFont("Segoe UI", 12, QFont.Bold))
        p.setPen(QColor(T["on"]))
        p.drawText(QRect(62, 4, 24, 24), Qt.AlignCenter, "✓")
    p.end()
    return pm


def visual_path():
    return mods_dir(VISUAL_MC) / VISUAL_FILE


def remove_visual():
    """Удаляет только файл визуала, остальные моды не трогает."""
    try:
        visual_path().unlink()
    except FileNotFoundError:
        pass


def dropbox_direct(url):
    if "dl=0" in url:
        return url.replace("dl=0", "dl=1")
    if "dl=1" in url:
        return url
    return url + ("&" if "?" in url else "?") + "dl=1"


def fmt_dl(n):
    n = int(n or 0)
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}".replace(".", ",") + " млн"
    return f"{n // 1000} тыс." if n >= 1000 else str(n)


def jar_icon(state, label="JAR"):
    """Мод в виде .jar-файла: коричневый — не скачан, зелёный — установлен."""
    body = {"on": T["acc_lo"], "off": "#555549"}.get(state, "#8a5a2b")
    fold = {"on": T["acc"], "off": "#3a3a33"}.get(state, "#5b3a19")
    pm = QPixmap(90, 110)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing, False)
    p.setPen(QPen(QColor("#1d0a12"), 4))
    p.setBrush(QColor(body))
    p.drawPolygon(QPolygon([QPoint(6, 6), QPoint(60, 6), QPoint(84, 30), QPoint(84, 104), QPoint(6, 104)]))
    p.setBrush(QColor(fold))
    p.drawPolygon(QPolygon([QPoint(60, 6), QPoint(60, 30), QPoint(84, 30)]))
    p.setPen(Qt.NoPen)
    for i in range(6):
        p.setBrush(QColor("#f4b93a" if i % 2 == 0 else "#1d0a12"))
        p.drawRect(30, 11 + i * 8, 10, 8)
    p.setFont(QFont("Consolas", 15, QFont.Bold))
    p.setPen(QColor("#fff3c8"))
    p.drawText(QRect(6, 68, 78, 32), Qt.AlignCenter, label)
    p.end()
    return pm


# ---------- потоки ----------
class InstallWorker(QThread):
    status, progress, done = Signal(str), Signal(int, int), Signal(bool, str)

    def __init__(self, loader, mc):
        super().__init__()
        self.loader, self.mc = loader, mc

    def run(self):
        mx = {"v": 1}
        cb = {"setStatus": lambda s: self.status.emit(str(s)),
              "setMax": lambda m: mx.update(v=max(int(m), 1)),
              "setProgress": lambda p: self.progress.emit(int(p), mx["v"])}
        try:
            if self.loader == "fabric":
                v = install_fabric(self.mc, cb)
            else:
                v = self.mc
                mll.install.install_minecraft_version(v, str(ROOT), callback=cb)
            if legacy_java(v):
                mll.runtime.install_jvm_runtime("jre-legacy", str(ROOT), callback=cb)
            (VERS / v / OK_MARK).write_text("ok")
            if v != self.mc and (VERS / self.mc / f"{self.mc}.json").exists():
                (VERS / self.mc / OK_MARK).write_text("ok")
            self.done.emit(True, "")
        except Exception as e:
            self.done.emit(False, friendly(e))


class VersionsWorker(QThread):
    loaded = Signal(list, str)

    def run(self):
        try:
            self.loaded.emit(mll.utils.get_version_list(), "")
        except Exception as e:
            self.loaded.emit([], friendly(e))


class ModsListWorker(QThread):
    loaded = Signal(str, str, list, str)

    def __init__(self, mc, query="", kind="mod"):
        super().__init__()
        self.mc, self.query, self.kind = mc, query, kind

    def run(self):
        try:
            if self.kind == "resourcepack":
                facets = [["project_type:resourcepack"], [f"versions:{self.mc}"]]
            elif self.kind == "datapack":
                facets = [["project_type:datapack"], [f"versions:{self.mc}"]]
            elif self.kind == "shader":
                facets = [["project_type:shader"], ["categories:iris"], [f"versions:{self.mc}"]]
            else:
                facets = [["project_type:mod"], ["categories:fabric"], [f"versions:{self.mc}"], ["client_side:required", "client_side:optional"]]
            p = {"facets": json.dumps(facets), "limit": 40, "index": "relevance" if self.query else "downloads"}
            if self.query:
                p["query"] = self.query
            self.loaded.emit(self.mc, self.query, mget("/search", **p)["hits"], "")
        except Exception as e:
            self.loaded.emit(self.mc, self.query, [], friendly(e))


class ModOpWorker(QThread):
    done = Signal(str, bool, str)

    def __init__(self, op, mc, hit):
        super().__init__()
        self.op, self.mc, self.hit = op, mc, hit

    def run(self):
        pid = self.hit["project_id"]
        try:
            if self.op == "install":
                try:
                    install_mod(self.mc, "legacy-fabric-api" if self.mc == "1.8.9" else "fabric-api", set())
                except Exception as e:
                    log(f"fabric api: {e}")
                install_mod(self.mc, pid, set())
            else:
                remove_mod(self.mc, pid)
            self.done.emit(pid, True, "")
        except Exception as e:
            self.done.emit(pid, False, friendly(e))


class VisualWorker(QThread):
    """enable — скачать, sync — скачать только если файла нет или он изменился."""
    done = Signal(bool, str, int)

    def __init__(self, op, known=0):
        super().__init__()
        self.op, self.known = op, known

    def run(self):
        dest = visual_path()
        try:
            url = dropbox_direct(VISUAL_URL.strip())
            if not url.startswith("http"):
                raise RuntimeError("В main.py не указана ссылка Dropbox (VISUAL_URL).")
            have = dest.exists()
            dest.parent.mkdir(parents=True, exist_ok=True)
            tmp = str(dest) + ".part"
            with requests.get(url, headers=UA, stream=True, timeout=60) as r:
                r.raise_for_status()
                remote = int(r.headers.get("content-length") or 0)
                if self.op == "sync" and have and remote and dest.stat().st_size == remote:
                    self.done.emit(True, "", remote)
                    return
                with open(tmp, "wb") as o:
                    for ch in r.iter_content(65536):
                        o.write(ch)
            if not zipfile.is_zipfile(tmp):
                os.remove(tmp)
                raise RuntimeError("Ссылка вернула не jar-файл. Проверьте, что ссылка Dropbox публичная и ведёт на файл.")
            os.replace(tmp, dest)
            try:
                install_mod(VISUAL_MC, "fabric-api", set())   # визуалу нужен Fabric API
            except Exception as e:
                log(f"fabric api for visual: {e}")
            self.done.emit(True, "", dest.stat().st_size)
        except Exception as e:
            if self.op == "sync" and dest.exists():            # нет сети, но файл уже есть: играем с ним
                self.done.emit(True, "", self.known)
            else:
                self.done.emit(False, friendly(e) + " Отключите визуал на вкладке «Визуал», чтобы играть без него.", 0)


class PackOpWorker(QThread):
    done = Signal(str, bool, str)

    def __init__(self, op, mc, kind, hit):
        super().__init__()
        self.op, self.mc, self.kind, self.hit = op, mc, kind, hit

    def run(self):
        pid = self.hit["project_id"]
        try:
            if self.op == "install":
                install_pack(self.mc, self.kind, pid)
            else:
                remove_pack(self.mc, pid)
            self.done.emit(pid, True, "")
        except Exception as e:
            self.done.emit(pid, False, friendly(e))


class DpOpWorker(QThread):
    done = Signal(str, bool, str)

    def __init__(self, op, world, hit):
        super().__init__()
        self.op, self.world, self.hit = op, world, hit

    def run(self):
        pid, w = self.hit["project_id"], self.world
        try:
            if self.op == "install":
                install_datapack(w["inst"], w["mc"], w["name"], pid, set())
            else:
                remove_datapack(w["inst"], w["name"], pid)
            self.done.emit(pid, True, "")
        except Exception as e:
            self.done.emit(pid, False, friendly(e))


class IconWorker(QThread):
    """Скачивает значки проектов Modrinth в кеш (по 8 параллельно), после каждого шлёт ready(project_id)."""
    ready = Signal(str)

    def __init__(self, items):
        super().__init__()
        self.items = items

    def run(self):
        ICONS.mkdir(parents=True, exist_ok=True)

        def get(it):
            pid, url = it
            try:
                r = requests.get(url, headers=UA, timeout=20)
                r.raise_for_status()
                if len(r.content) > 3_000_000:
                    return pid, False
                tmp = ICONS / (pid + ".part")
                tmp.write_bytes(r.content)
                os.replace(tmp, ICONS / pid)
                return pid, True
            except Exception as e:
                log(f"icon {pid}: {e}")
                return pid, False

        with ThreadPoolExecutor(8) as ex:
            for f in as_completed([ex.submit(get, it) for it in self.items]):
                pid, ok = f.result()
                if ok:
                    self.ready.emit(pid)


QSS = """
QWidget{background:#0f1b11;color:#e9f6de;font-family:"Segoe UI";font-size:15px}
QFrame#nav{background:#1a2b1d;border-right:4px solid #1d0a12}
QFrame#card{background:#1a2b1d;border:4px solid #1d0a12}
QLabel,QCheckBox,QSlider{background:transparent}
QLabel#brand{background:#6fc42a;color:#10270a;font-size:26px;font-weight:bold;padding:2px 14px 4px;border:3px solid #1d0a12}
QLabel#h{font-size:22px;font-weight:bold}
QLabel#muted{color:#9db896;font-size:13px}
QPushButton#navbtn{background:transparent;border:0;border-left:6px solid transparent;text-align:left;padding:12px 14px;font-size:16px}
QPushButton#navbtn:hover{background:#243a27}
QPushButton#navbtn:checked{background:#243a27;border-left:6px solid #6fc42a}
QPushButton#seg{background:#1a2b1d;border:3px solid #1d0a12;padding:8px 18px;font-size:16px}
QPushButton#seg:hover:!checked{background:#243a27}
QPushButton#seg:checked{background:#6fc42a;color:#10270a;font-weight:bold}
QPushButton#seg:disabled{color:#4b5c47;background:#2d3c2f}
QPushButton#play,QPushButton#btn{color:#10270a;font-weight:bold;border:3px solid #1d0a12;
 background:qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #a4ee62,stop:0.1 #6fc42a,stop:0.82 #6fc42a,stop:0.83 #3b7d15,stop:1 #3b7d15)}
QPushButton#play{font-size:26px;padding:14px}
QPushButton#btn{font-size:16px;padding:9px 16px}
QPushButton#play:hover,QPushButton#btn:hover{background:qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #bff58a,stop:0.1 #86d84a,stop:0.82 #86d84a,stop:0.83 #4a9120,stop:1 #4a9120)}
QPushButton#play:pressed,QPushButton#btn:pressed{padding-top:16px}
QPushButton#play:disabled,QPushButton#btn:disabled{color:#4b5c47;background:#2d3c2f}
QToolButton#jar{background:transparent;border:3px solid transparent;color:#e9f6de;font-size:14px;padding:8px}
QToolButton#jar:hover{background:#243a27;border-color:#3b7d15}
QToolButton#jar:disabled{color:#7b8d77}
QScrollArea{border:0;background:transparent}
QScrollBar:vertical{background:#0f1b11;width:14px}
QScrollBar::handle:vertical{background:#3b7d15;min-height:30px;border:2px solid #1d0a12}
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical{height:0}
QLineEdit,QComboBox{background:#0f1b11;border:3px solid #1d0a12;padding:9px 12px;font-size:16px;selection-background-color:#3b7d15}
QLineEdit:focus,QComboBox:focus{border-color:#6fc42a}
QComboBox::drop-down{border:0;width:30px}
QComboBox::down-arrow{width:0;height:0;border-left:6px solid transparent;border-right:6px solid transparent;border-top:8px solid #a4ee62}
QComboBox QAbstractItemView{background:#1a2b1d;border:3px solid #1d0a12;selection-background-color:#3b7d15;outline:0}
QListWidget{background:#0f1b11;border:3px solid #1d0a12;outline:0}
QListWidget::item{padding:8px 10px}
QListWidget::item:selected{background:#3b7d15;color:#ffffff}
QProgressBar{background:#0f1b11;border:3px solid #1d0a12;min-height:20px;max-height:20px;text-align:center;color:#e9f6de}
QProgressBar::chunk{background:#6fc42a}
QSlider::groove:horizontal{height:10px;background:#0f1b11;border:3px solid #1d0a12}
QSlider::handle:horizontal{width:18px;margin:-9px 0;background:#6fc42a;border:3px solid #1d0a12}
QCheckBox::indicator{width:20px;height:20px;border:3px solid #1d0a12;background:#0f1b11}
QCheckBox::indicator:checked{background:#6fc42a}
"""


def build_qss(t):
    inv = {BASE[k]: t[k] for k in BASE}
    return re.sub("|".join(re.escape(h) for h in inv), lambda m: inv[m.group(0)], QSS)


def dir_size(d):
    return sum(p.stat().st_size for p in Path(d).rglob("*") if p.is_file())


class Main(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Mcsv Launcher")
        self.resize(1040, 720)
        self.setMinimumSize(900, 660)
        self.cfg, self.api, self.busy = load_cfg(), {}, False
        self.vmode = "vanilla"
        self.mods_mc = self.cfg["version"] if self.cfg["version"] in FAV else "1.21.1"
        self.mods, self.mod_busy, self.mods_loaded = [], set(), False
        self.pk_mc, self.pk_kind, self.packs, self.pk_busy, self.packs_loaded = self.mods_mc, "resourcepack", [], set(), False
        self.dp_worlds, self.dp_cur, self.dps, self.dp_busy, self.dps_loaded = [], None, [], set(), False
        self.icon_pending = set()
        self.iw = self.vw = self.mw = self.proc = None
        self.vis_busy = False
        self.ws = []
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll_game)

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        nav = QFrame()
        nav.setObjectName("nav")
        nav.setFixedWidth(230)
        nl = QVBoxLayout(nav)
        nl.setContentsMargins(16, 20, 16, 16)
        nl.setSpacing(8)
        brand = QLabel("Mcsv")
        brand.setObjectName("brand")
        brand.setAlignment(Qt.AlignCenter)
        nl.addWidget(brand)
        nl.addSpacing(14)
        self.stack, self.group = QStackedWidget(), QButtonGroup(self)
        pages = [("Играть", self.page_play()), ("Версии", self.page_versions()), ("Моды", self.page_mods()), ("Пакеты", self.page_packs()), ("Датапаки", self.page_dp()), ("Визуал", self.page_visual()), ("Настройки", self.page_settings())]
        for i, (t, p) in enumerate(pages):
            b = QPushButton(t)
            b.setObjectName("navbtn")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            self.group.addButton(b, i)
            nl.addWidget(b)
            self.stack.addWidget(p)
        self.group.button(0).setChecked(True)
        self.group.idClicked.connect(self.on_tab)
        nl.addStretch()
        self.foot = QLabel()
        self.foot.setObjectName("muted")
        nl.addWidget(self.foot)
        root.addWidget(nav)
        root.addWidget(self.stack, 1)
        self.refresh_all()
        self.load_versions()

    # ---------- страницы ----------
    def page_play(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(32, 24, 32, 24)
        v.setAlignment(Qt.AlignTop | Qt.AlignHCenter)
        logo = QLabel()
        logo.setPixmap(QPixmap(res("assets/logo.png")).scaledToWidth(520, Qt.SmoothTransformation))
        logo.setAlignment(Qt.AlignCenter)
        v.addWidget(logo)
        v.addSpacing(18)
        card = QFrame()
        card.setObjectName("card")
        card.setFixedWidth(560)
        c = QVBoxLayout(card)
        c.setContentsMargins(22, 22, 22, 22)
        c.setSpacing(10)
        c.addWidget(self.muted("Ник"))
        self.nick = QLineEdit(self.cfg["nick"])
        self.nick.setMaxLength(16)
        self.nick.textChanged.connect(lambda t: self.save(nick=t))
        c.addWidget(self.nick)
        c.addWidget(self.muted("Версия"))
        self.cb = QComboBox()
        self.cb.currentIndexChanged.connect(self.on_combo)
        c.addWidget(self.cb)
        c.addSpacing(6)
        self.play = QPushButton("Играть")
        self.play.setObjectName("play")
        self.play.setCursor(Qt.PointingHandCursor)
        self.play.clicked.connect(self.on_play)
        c.addWidget(self.play)
        self.pb = QProgressBar()
        self.pb.setRange(0, 1)
        self.pb.setValue(0)
        c.addWidget(self.pb)
        self.st = self.muted("Готов к запуску")
        self.st.setWordWrap(True)
        c.addWidget(self.st)
        v.addWidget(card, alignment=Qt.AlignHCenter)
        return w

    def seg(self, labels, on_change, current):
        row, g = QHBoxLayout(), QButtonGroup(self)
        row.setSpacing(0)
        for i, t in enumerate(labels):
            b = QPushButton(t)
            b.setObjectName("seg")
            b.setCheckable(True)
            b.setChecked(t == current)
            b.setCursor(Qt.PointingHandCursor)
            g.addButton(b, i)
            row.addWidget(b)
        row.addStretch()
        g.idClicked.connect(lambda i: on_change(labels[i]))
        return row

    def page_versions(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(32, 24, 32, 24)
        v.setSpacing(12)
        h = QLabel("Версии")
        h.setObjectName("h")
        v.addWidget(h)
        v.addLayout(self.seg(["Vanilla", "Fabric"], self.set_vmode, "Vanilla"))
        top = QHBoxLayout()
        self.flt = QComboBox()
        self.flt.addItems(list(FILTERS))
        self.flt.currentIndexChanged.connect(lambda _: self.refill_list())
        top.addWidget(self.flt, 1)
        self.b_reload = self.button("Обновить список", self.load_versions)
        top.addWidget(self.b_reload)
        v.addLayout(top)
        self.lst = QListWidget()
        self.lst.itemDoubleClicked.connect(lambda _: self.choose())
        v.addWidget(self.lst, 1)
        row = QHBoxLayout()
        self.b_choose = self.button("Выбрать", self.choose)
        self.b_dl = self.button("Скачать", self.download)
        self.b_del = self.button("Удалить", self.delete)
        for b in (self.b_choose, self.b_dl, self.b_del):
            row.addWidget(b)
        v.addLayout(row)
        self.vs = self.muted("")
        self.vs.setWordWrap(True)
        v.addWidget(self.vs)
        return w

    def page_mods(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(32, 24, 32, 24)
        v.setSpacing(12)
        h = QLabel("Моды Fabric")
        h.setObjectName("h")
        v.addWidget(h)
        v.addLayout(self.seg(FAV, self.set_mods_mc, self.mods_mc))
        self.mq = QLineEdit()
        self.mq.setPlaceholderText("Поиск модов для выбранной версии…")
        self.mq.setClearButtonEnabled(True)
        self.qtimer = QTimer(self)
        self.qtimer.setSingleShot(True)
        self.qtimer.setInterval(450)
        self.qtimer.timeout.connect(self.load_mods)
        self.mq.textChanged.connect(lambda _: self.qtimer.start())
        v.addWidget(self.mq)
        self.ms = self.muted("")
        self.ms.setWordWrap(True)
        v.addWidget(self.ms)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        inner = QWidget()
        self.grid = QGridLayout(inner)
        self.grid.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.grid.setSpacing(10)
        sc.setWidget(inner)
        v.addWidget(sc, 1)
        return w

    def page_packs(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(32, 24, 32, 24)
        v.setSpacing(12)
        h = QLabel("Ресурспаки и шейдеры")
        h.setObjectName("h")
        v.addWidget(h)
        v.addLayout(self.seg(FAV, self.set_pk_mc, self.pk_mc))
        v.addLayout(self.seg(["Ресурспаки", "Шейдеры"], self.set_pk_kind, "Ресурспаки"))
        self.pq = QLineEdit()
        self.pq.setPlaceholderText("Поиск для выбранной версии…")
        self.pq.setClearButtonEnabled(True)
        self.pqtimer = QTimer(self)
        self.pqtimer.setSingleShot(True)
        self.pqtimer.setInterval(450)
        self.pqtimer.timeout.connect(self.load_packs)
        self.pq.textChanged.connect(lambda _: self.pqtimer.start())
        v.addWidget(self.pq)
        self.ps = self.muted("")
        self.ps.setWordWrap(True)
        v.addWidget(self.ps)
        self.iris_card = QFrame()
        self.iris_card.setObjectName("card")
        ic = QVBoxLayout(self.iris_card)
        ic.setContentsMargins(18, 18, 18, 18)
        il = QLabel("Шейдеры работают через мод Iris Shaders (вместе с Sodium). Для этой версии он ещё не установлен.")
        il.setWordWrap(True)
        ic.addWidget(il)
        self.iris_btn = self.button("Установить Iris Shaders", self.install_iris)
        ic.addWidget(self.iris_btn, alignment=Qt.AlignLeft)
        v.addWidget(self.iris_card)
        self.iris_card.hide()
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        inner = QWidget()
        self.pgrid = QGridLayout(inner)
        self.pgrid.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.pgrid.setSpacing(10)
        sc.setWidget(inner)
        v.addWidget(sc, 1)
        return w

    def page_dp(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(32, 24, 32, 24)
        v.setSpacing(12)
        h = QLabel("Датапаки")
        h.setObjectName("h")
        v.addWidget(h)
        v.addWidget(self.muted("Мир"))
        row = QHBoxLayout()
        self.dw = QComboBox()
        self.dw.currentIndexChanged.connect(self.on_dp_world)
        row.addWidget(self.dw, 1)
        row.addWidget(self.button("Обновить миры", self.refresh_worlds))
        row.addWidget(self.button("Папка датапаков", self.open_dp_dir))
        v.addLayout(row)
        self.dver = self.muted("")
        self.dver.setWordWrap(True)
        v.addWidget(self.dver)
        self.dq = QLineEdit()
        self.dq.setPlaceholderText("Поиск датапаков для версии мира…")
        self.dq.setClearButtonEnabled(True)
        self.dqtimer = QTimer(self)
        self.dqtimer.setSingleShot(True)
        self.dqtimer.setInterval(450)
        self.dqtimer.timeout.connect(self.load_dps)
        self.dq.textChanged.connect(lambda _: self.dqtimer.start())
        v.addWidget(self.dq)
        self.dsl = self.muted("")
        self.dsl.setWordWrap(True)
        v.addWidget(self.dsl)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        inner = QWidget()
        self.dgrid = QGridLayout(inner)
        self.dgrid.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.dgrid.setSpacing(10)
        sc.setWidget(inner)
        v.addWidget(sc, 1)
        return w

    def page_visual(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(32, 24, 32, 24)
        v.setSpacing(12)
        v.setAlignment(Qt.AlignTop)
        h = QLabel("Визуал")
        h.setObjectName("h")
        v.addWidget(h)
        card = QFrame()
        card.setObjectName("card")
        card.setMaximumWidth(560)
        c = QVBoxLayout(card)
        c.setContentsMargins(22, 22, 22, 22)
        c.setSpacing(12)
        t = QLabel("Mcsv Visual")
        t.setObjectName("h")
        c.addWidget(t)
        c.addWidget(self.muted("Фирменный визуал Mcsv. При включении лаунчер скачивает его в папку модов игры (1.21.11, Fabric), при выключении удаляет только его."))
        c.addWidget(self.muted("Будет доступен для: 1.21.11"))
        self.vis_btn = QPushButton("Выключен")
        self.vis_btn.setObjectName("seg")
        self.vis_btn.setCheckable(True)
        self.vis_btn.setCursor(Qt.PointingHandCursor)
        self.vis_btn.toggled.connect(self.on_visual)
        c.addWidget(self.vis_btn, alignment=Qt.AlignLeft)
        self.vis_hint = self.muted("")
        self.vis_hint.setWordWrap(True)
        c.addWidget(self.vis_hint)
        self.vis_pick = self.button("Выбрать 1.21.11", lambda: (self.save(version="1.21.11"), self.refresh_all()))
        c.addWidget(self.vis_pick, alignment=Qt.AlignLeft)
        v.addWidget(card)
        return w

    def on_visual(self, on):
        self.save(visual=bool(on))
        if not on:
            try:
                remove_visual()
                msg, bad = "Визуал выключен и удалён из папки игры.", False
            except Exception as e:
                msg, bad = friendly(e), True
            self.update_visual()
            self.set_label(self.vis_hint, msg, bad)
            return
        self.vis_busy = True
        self.save(loader="fabric")          # визуал — это мод Fabric
        self.refresh_all()
        self.set_label(self.vis_hint, "Скачиваю визуал…")
        w = VisualWorker("enable")
        w.done.connect(self.on_visual_done)
        self.keep(w)

    def on_visual_done(self, ok, err, size):
        self.vis_busy = False
        if ok:
            self.save(visual_size=size)
            self.update_visual()
            self.set_label(self.vis_hint, "Визуал включён и лежит в папке модов игры (1.21.11 · Fabric).")
        else:
            self.save(visual=False)
            self.update_visual()
            self.set_label(self.vis_hint, err, True)

    def update_visual(self):
        ok = self.cfg["version"] == "1.21.11"
        self.vis_btn.blockSignals(True)
        self.vis_btn.setChecked(ok and bool(self.cfg["visual"]))
        self.vis_btn.blockSignals(False)
        self.vis_btn.setText("Включён" if self.vis_btn.isChecked() else "Выключен")
        self.vis_btn.setEnabled(ok and not self.vis_busy)
        self.vis_pick.setVisible(not ok)
        self.set_label(self.vis_hint, "Доступно для выбранной версии 1.21.11." if ok else
                       f"Сейчас выбрана {self.cfg['version']}. Визуал доступен только для 1.21.11.")

    def page_settings(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(32, 24, 32, 24)
        v.setSpacing(12)
        v.setAlignment(Qt.AlignTop)
        h = QLabel("Настройки")
        h.setObjectName("h")
        v.addWidget(h)
        self.ram_l = QLabel()
        v.addWidget(self.ram_l)
        self.ram = QSlider(Qt.Horizontal)
        self.ram.setRange(2, 16)
        self.ram.setValue(int(self.cfg["ram"]))
        self.ram.valueChanged.connect(lambda x: (self.save(ram=x), self.refresh_all()))
        v.addWidget(self.ram)
        self.hide_cb = QCheckBox("Скрывать лаунчер во время игры")
        self.hide_cb.setChecked(bool(self.cfg["hide"]))
        self.hide_cb.toggled.connect(lambda x: self.save(hide=x))
        v.addWidget(self.hide_cb)
        v.addWidget(QLabel("Цветовая тема"))
        v.addLayout(self.seg(list(THEMES), self.on_theme, self.cfg.get("theme", "Зелёный")))
        v.addWidget(QLabel("Запуск Java"))
        v.addLayout(self.seg(["java.exe", "javaw.exe"], lambda t: self.save(java=t[:-4]), self.cfg.get("java", "javaw") + ".exe"))
        v.addWidget(self.muted("javaw.exe — без консоли (по умолчанию). java.exe — ошибки Java попадают в лог, удобно искать проблемы."))
        row = QHBoxLayout()
        row.addWidget(self.button("Открыть папку лаунчера", lambda: open_folder(ROOT)))
        row.addWidget(self.button("Очистить кеш", self.clear_cache))
        row.addStretch()
        v.addLayout(row)
        self.cache_l = self.muted("")
        self.cache_l.setWordWrap(True)
        v.addWidget(self.cache_l)
        v.addWidget(self.muted(f"Файлы игры: {ROOT}\nЛог: {LOG}"))
        return w

    # ---------- тема и кеш ----------
    def on_theme(self, name):
        T.update(THEMES[name])
        self.save(theme=name)
        QApplication.instance().setStyleSheet(build_qss(T))
        self.fill_mods()
        self.fill_packs()
        self.fill_dps()
        self.update_visual()
        self.refill_list()

    def clear_cache(self):
        if self.busy or (self.proc and self.proc.poll() is None):
            self.set_label(self.cache_l, "Сначала закройте игру и дождитесь конца загрузок.", True)
            return
        freed, targets = 0, [LOG] + list(ROOT.glob("**/*.part"))
        for d in (ROOT / "instances").glob("*"):
            targets += [d / "logs", d / "crash-reports"]
        for t in targets:
            try:
                if t.is_dir():
                    freed += dir_size(t)
                    shutil.rmtree(t)
                elif t.exists():
                    freed += t.stat().st_size
                    t.unlink()
            except Exception as e:
                log(f"cache: {t}: {e}")
        mb = f"{freed / 1048576:.1f}".replace(".", ",")
        self.set_label(self.cache_l, f"Кеш очищен: освобождено {mb} МБ (логи, отчёты о вылетах, недокачанные файлы). Миры, моды и версии не тронуты.")

    # ---------- мелочи ----------
    def muted(self, t):
        l = QLabel(t)
        l.setObjectName("muted")
        return l

    def button(self, t, fn):
        b = QPushButton(t)
        b.setObjectName("btn")
        b.setCursor(Qt.PointingHandCursor)
        b.clicked.connect(fn)
        return b

    def save(self, **kw):
        self.cfg.update(kw)
        try:
            ROOT.mkdir(parents=True, exist_ok=True)
            CFG.write_text(json.dumps(self.cfg, ensure_ascii=False), encoding="utf-8")
        except Exception:
            pass

    def keep(self, w):
        """Держим ссылку на поток, пока он реально не завершится (иначе Qt роняет программу)."""
        self.ws.append(w)
        w.finished.connect(lambda: self.reap(w))
        w.start()

    def reap(self, w):
        w.wait()
        if w in self.ws:
            self.ws.remove(w)

    def set_label(self, lab, t, err=False):
        lab.setText(t)
        lab.setStyleSheet("color:#ff7d6e" if err else f"color:{T['muted']}")

    def set_status(self, t, err=False):
        self.set_label(self.st, t, err)

    def set_busy(self, b):
        self.busy = b
        for w in (self.play, self.cb, self.b_dl, self.b_del, self.b_choose):
            w.setEnabled(not b)

    def on_tab(self, i):
        self.stack.setCurrentIndex(i)
        if i == 2 and not self.mods_loaded:
            self.load_mods()
        if i == 3 and not self.packs_loaded:
            self.load_packs()
        if i == 4:
            self.refresh_worlds()

    def entries(self):
        out = [(l, m) for m in FAV for l in ("vanilla", "fabric")]
        for d in sorted(VERS.glob("*")):
            if (d / OK_MARK).exists() and not d.name.startswith("fabric-loader-") and ("vanilla", d.name) not in out:
                out.append(("vanilla", d.name))
        cur = (self.cfg["loader"], self.cfg["version"])
        return out if cur in out else out + [cur]

    def refresh_all(self):
        ents = self.entries()
        cur = (self.cfg["loader"], self.cfg["version"])
        self.cb.blockSignals(True)
        self.cb.clear()
        for l, m in ents:
            self.cb.addItem(f"{m}  ·  {LOADER_RU[l]}   " + ("✓" if vid(l, m) else "(будет скачана)"), f"{l}|{m}")
        self.cb.setCurrentIndex(ents.index(cur))
        self.cb.blockSignals(False)
        self.update_summary()
        self.refill_list()

    def update_summary(self):
        l, m = self.cfg["loader"], self.cfg["version"]
        self.play.setText("Играть" if vid(l, m) else "Скачать и играть")
        self.ram_l.setText(f"Оперативная память: {self.cfg['ram']} ГБ")
        self.foot.setText(f"{m} · {LOADER_RU[l]} · {self.cfg['ram']} ГБ")
        self.update_visual()

    def on_combo(self, _):
        d = self.cb.currentData()
        if d:
            l, m = d.split("|", 1)
            self.save(loader=l, version=m)
            self.update_summary()

    # ---------- вкладка «Версии» ----------
    def set_vmode(self, t):
        self.vmode = t.lower()
        van = self.vmode == "vanilla"
        self.flt.setVisible(van)
        self.b_reload.setVisible(van)
        self.refill_list()

    def load_versions(self):
        self.b_reload.setEnabled(False)
        self.set_label(self.vs, "Загрузка списка версий…")
        w = VersionsWorker()
        w.loaded.connect(self.on_versions)
        self.keep(w)

    def on_versions(self, items, err):
        self.b_reload.setEnabled(True)
        self.api = {x["id"]: x for x in items}
        self.refill_list()

    def refill_list(self):
        self.lst.clear()
        if self.vmode == "fabric":
            rows = [(m, "Fabric" + (" (Legacy Fabric)" if m == "1.8.9" else ""), "") for m in FAV]
            hint = "Fabric ставится вместе с игрой автоматически. Для 1.8.9 используется Legacy Fabric."
        else:
            t = FILTERS[self.flt.currentText()]
            items = [self.api.get(i, {"id": i, "type": "release"}) for i in FAV] if t is None else [x for x in self.api.values() if x["type"] == t]
            rows = []
            for x in items:
                rt = x.get("releaseTime")
                rows.append((x["id"], TYPE_RU.get(x["type"], x["type"]), rt.strftime("%d.%m.%Y") if hasattr(rt, "strftime") else ""))
            hint = "Двойной щелчок или «Выбрать» — сделать версию активной. ✓ — уже скачана."
            if not self.api:
                hint = "Полный список Mojang не загружен (нет сети?). Избранные версии доступны."
        for mc, kind, date in rows:
            it = QListWidgetItem(f"{'✓' if vid(self.vmode, mc) else '·'}   {mc}      {kind}      {date}")
            it.setData(Qt.UserRole, mc)
            self.lst.addItem(it)
        self.set_label(self.vs, hint)

    def selected(self):
        it = self.lst.currentItem()
        return it.data(Qt.UserRole) if it else None

    def choose(self):
        mc = self.selected()
        if mc:
            self.save(loader=self.vmode, version=mc)
            self.refresh_all()
            self.group.button(0).click()

    def download(self):
        mc = self.selected()
        if mc and not self.busy:
            self.save(loader=self.vmode, version=mc)
            self.refresh_all()
            self.group.button(0).click()
            self.start_install(self.vmode, mc, False)

    def delete(self):
        mc = self.selected()
        if not mc or self.busy:
            return
        v = vid(self.vmode, mc)
        if not v:
            self.set_label(self.vs, f"{mc} ({LOADER_RU[self.vmode]}) не скачана.")
            return
        if QMessageBox.question(self, "Удалить версию", f"Удалить {mc} ({LOADER_RU[self.vmode]})? Миры и моды (папка instances) останутся.") != QMessageBox.Yes:
            return
        try:
            shutil.rmtree(VERS / v)
            self.set_label(self.vs, f"{mc} ({LOADER_RU[self.vmode]}) удалена.")
        except Exception as e:
            self.set_label(self.vs, friendly(e), True)
        self.refresh_all()

    # ---------- вкладка «Моды» ----------
    def set_mods_mc(self, mc):
        self.mods_mc = mc
        self.load_mods()

    def load_mods(self):
        self.mods_loaded = True
        self.mods = []
        self.fill_mods()
        q = self.mq.text().strip()
        self.set_label(self.ms, f"Поиск «{q}» для Fabric {self.mods_mc}…" if q else f"Загрузка популярных модов для Fabric {self.mods_mc}…")
        w = ModsListWorker(self.mods_mc, q)
        w.loaded.connect(self.on_mods)
        self.keep(w)

    def on_mods(self, mc, q, hits, err):
        if mc != self.mods_mc or q != self.mq.text().strip():
            return
        self.mods = hits
        self.fill_mods()
        if err:
            self.set_label(self.ms, err, True)
        elif q and not hits:
            self.set_label(self.ms, f"Для Fabric {mc} мода «{q}» нет — такие моды не показываются.")
        elif q:
            self.set_label(self.ms, f"Найдено для Fabric {mc}: {len(hits)}. Показаны только моды, которые есть для этой версии.")
        else:
            self.set_label(self.ms, f"Fabric {mc}: {len(hits)} популярных модов (остальные — через поиск). Нажмите на файл, чтобы скачать или удалить. "
                                    f"Чтобы играть с модами, выберите «{mc} · Fabric» на вкладке «Играть».")

    def fill_tiles(self, grid, items, installed, busy, label, click):
        btns = {}
        while grid.count():
            w = grid.takeAt(0).widget()
            if w:
                w.deleteLater()
        for i, h in enumerate(items):
            on, bz = h["project_id"] in installed, h["project_id"] in busy
            title = h["title"] if len(h["title"]) <= 20 else h["title"][:19] + "…"
            b = QToolButton()
            b.setObjectName("jar")
            b.setIcon(QIcon(tile_pix(h, on, label)))
            b.setIconSize(QSize(90, 110))
            b.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
            b.setText(f"{title}\n" + ("Подождите…" if bz else "Установлено · удалить" if on else f"Скачать · ↓ {fmt_dl(h.get('downloads'))}"))
            b.setToolTip(h.get("description", ""))
            b.setFixedSize(176, 200)
            b.setEnabled(not bz)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _, h=h: click(h))
            grid.addWidget(b, i // 4, i % 4)
            btns[h["project_id"]] = (b, h, on, label)
        grid._btns = btns
        need = [(h["project_id"], h["icon_url"]) for h in items
                if h.get("icon_url") and not (ICONS / h["project_id"]).exists() and h["project_id"] not in self.icon_pending]
        if need:
            self.icon_pending.update(p for p, _ in need)
            w = IconWorker(need)
            w.ready.connect(self.on_icon)
            self.keep(w)

    def on_icon(self, pid):
        """Значок скачался — подменяем иконку на уже нарисованных плитках, не перестраивая список."""
        for grid in (self.grid, self.pgrid, self.dgrid):
            e = getattr(grid, "_btns", {}).get(pid)
            if e:
                try:
                    e[0].setIcon(QIcon(tile_pix(e[1], e[2], e[3])))
                except RuntimeError:
                    pass

    def fill_mods(self):
        self.fill_tiles(self.grid, self.mods, read_man(self.mods_mc), self.mod_busy, "JAR", self.toggle_mod)

    def fill_packs(self):
        self.fill_tiles(self.pgrid, self.packs, read_packs(self.pk_mc), self.pk_busy, "ZIP", self.toggle_pack)

    def toggle_mod(self, h):
        pid, mc = h["project_id"], self.mods_mc
        if pid in self.mod_busy:
            return
        op = "remove" if pid in read_man(mc) else "install"
        self.mod_busy.add(pid)
        self.fill_mods()
        w = ModOpWorker(op, mc, h)
        w.done.connect(lambda p, ok, err: self.on_mod_done(p, ok, err, h["title"]))
        self.keep(w)

    def on_mod_done(self, pid, ok, err, title):
        self.mod_busy.discard(pid)
        self.fill_mods()
        self.set_label(self.ms, f"{title}: готово" if ok else f"{title}: {err}", not ok)

    # ---------- ресурспаки и шейдеры ----------
    def set_pk_mc(self, mc):
        self.pk_mc = mc
        self.load_packs()

    def set_pk_kind(self, t):
        self.pk_kind = "shader" if t == "Шейдеры" else "resourcepack"
        self.load_packs()

    def load_packs(self):
        self.packs_loaded = True
        self.packs = []
        self.fill_packs()
        need = self.pk_kind == "shader" and not iris_installed(self.pk_mc)
        self.iris_card.setVisible(need)
        self.pq.setVisible(not need)
        if need:
            self.set_label(self.ps, f"Шейдеры доступны только с Iris Shaders. Для {self.pk_mc} он пока не установлен.")
            return
        q, kind = self.pq.text().strip(), self.pk_kind
        self.set_label(self.ps, f"Поиск «{q}» для {self.pk_mc}…" if q else f"Загрузка популярного для {self.pk_mc}…")
        w = ModsListWorker(self.pk_mc, q, kind)
        w.loaded.connect(lambda mc, q2, hits, err: self.on_packs(kind, mc, q2, hits, err))
        self.keep(w)

    def on_packs(self, kind, mc, q, hits, err):
        if kind != self.pk_kind or mc != self.pk_mc or q != self.pq.text().strip():
            return
        self.packs = hits
        self.fill_packs()
        if err:
            self.set_label(self.ps, err, True)
        elif not hits:
            self.set_label(self.ps, f"Для {mc} ничего не найдено — то, чего нет для этой версии, не показывается.")
        elif kind == "shader":
            self.set_label(self.ps, f"Найдено: {len(hits)}. После скачивания включите шейдер в игре: Настройки видео → Шейдеры.")
        else:
            self.set_label(self.ps, f"Найдено: {len(hits)}. Ресурспак попадёт и в Vanilla, и в Fabric этой версии. Включите его в игре: Настройки → Ресурспаки.")

    def toggle_pack(self, h):
        pid, mc, kind = h["project_id"], self.pk_mc, self.pk_kind
        if pid in self.pk_busy:
            return
        op = "remove" if pid in read_packs(mc) else "install"
        self.pk_busy.add(pid)
        self.fill_packs()
        w = PackOpWorker(op, mc, kind, h)
        w.done.connect(lambda p, ok, err: self.on_pack_done(p, ok, err, h["title"]))
        self.keep(w)

    def on_pack_done(self, pid, ok, err, title):
        self.pk_busy.discard(pid)
        self.fill_packs()
        self.set_label(self.ps, f"{title}: готово" if ok else f"{title}: {err}", not ok)

    def install_iris(self):
        mc = self.pk_mc
        self.iris_btn.setEnabled(False)
        self.set_label(self.ps, f"Устанавливаю Iris Shaders для {mc}…")
        w = ModOpWorker("install", mc, {"project_id": "iris", "title": "Iris Shaders"})
        w.done.connect(lambda p, ok, err: self.on_iris_done(mc, ok, err))
        self.keep(w)

    def on_iris_done(self, mc, ok, err):
        self.iris_btn.setEnabled(True)
        self.fill_mods()
        if mc != self.pk_mc:
            return
        if ok:
            self.load_packs()
        else:
            self.set_label(self.ps, f"Iris для {mc}: {err}", True)

    # ---------- датапаки ----------
    def refresh_worlds(self):
        self.dp_worlds = list_worlds()
        prev = (self.dp_cur["inst"], self.dp_cur["name"]) if self.dp_cur else None
        self.dw.blockSignals(True)
        self.dw.clear()
        sel = 0
        for i, w in enumerate(self.dp_worlds):
            self.dw.addItem(f"{w['name']}   ·   {w['mc']} {LOADER_RU[w['loader']]}")
            if (w["inst"], w["name"]) == prev:
                sel = i
        self.dw.setCurrentIndex(sel if self.dp_worlds else -1)
        self.dw.blockSignals(False)
        if not self.dp_worlds:
            self.dp_cur, self.dps = None, []
            self.fill_dps()
            self.set_label(self.dver, "")
            self.set_label(self.dsl, "Миров пока нет. Запустите игру, создайте мир, закройте игру и нажмите «Обновить миры».")
            return
        self.on_dp_world(sel)

    def on_dp_world(self, i):
        if not (0 <= i < len(self.dp_worlds)):
            return
        w = self.dp_worlds[i]
        same = self.dp_cur and (self.dp_cur["inst"], self.dp_cur["name"]) == (w["inst"], w["name"])
        self.dp_cur = w
        if same and self.dps_loaded:
            self.fill_dps()
        else:
            self.load_dps()

    def load_dps(self):
        w = self.dp_cur
        if not w:
            return
        mc = w["mc"]
        self.dps_loaded = True
        self.dps = []
        self.fill_dps()
        self.set_label(self.dver, f"Версия мира: {mc} ({LOADER_RU[w['loader']]}). Показываются датапаки, которые есть именно для {mc}.")
        if not dp_supported(mc):
            self.dq.setEnabled(False)
            self.set_label(self.dsl, f"Датапаки появились в Minecraft 1.13, для {mc} их не существует.", True)
            return
        self.dq.setEnabled(True)
        q = self.dq.text().strip()
        self.set_label(self.dsl, f"Поиск «{q}» для {mc}…" if q else f"Загрузка популярных датапаков для {mc}…")
        wk = ModsListWorker(mc, q, "datapack")
        wk.loaded.connect(self.on_dps)
        self.keep(wk)

    def on_dps(self, mc, q, hits, err):
        if not self.dp_cur or mc != self.dp_cur["mc"] or q != self.dq.text().strip():
            return
        self.dps = hits
        self.fill_dps()
        if err:
            self.set_label(self.dsl, err, True)
        elif not hits:
            self.set_label(self.dsl, f"Для {mc} ничего не найдено — то, чего нет для этой версии, не показывается.")
        else:
            self.set_label(self.dsl, f"Найдено: {len(hits)}. Нажмите на значок, чтобы поставить датапак в мир «{self.dp_cur['name']}» или удалить. "
                                     "Он заработает при следующем входе в мир (или командой /reload).")

    def fill_dps(self):
        w = self.dp_cur
        self.fill_tiles(self.dgrid, self.dps, read_dp(w["inst"], w["name"]) if w else {}, self.dp_busy, "DATA", self.toggle_dp)

    def toggle_dp(self, h):
        w, pid = self.dp_cur, h["project_id"]
        if not w or pid in self.dp_busy:
            return
        op = "remove" if pid in read_dp(w["inst"], w["name"]) else "install"
        self.dp_busy.add(pid)
        self.fill_dps()
        wk = DpOpWorker(op, w, h)
        wk.done.connect(lambda p, ok, err: self.on_dp_done(op, w, p, ok, err, h["title"]))
        self.keep(wk)

    def on_dp_done(self, op, w, pid, ok, err, title):
        self.dp_busy.discard(pid)
        self.fill_dps()
        if not ok:
            self.set_label(self.dsl, f"{title}: {err}", True)
        elif op == "install":
            self.set_label(self.dsl, f"{title}: установлен в мир «{w['name']}». Заработает при входе в мир (или командой /reload).")
        else:
            self.set_label(self.dsl, f"{title}: удалён из мира «{w['name']}».")

    def open_dp_dir(self):
        if self.dp_cur:
            open_folder(dp_dir(self.dp_cur["inst"], self.dp_cur["name"]))

    # ---------- установка и запуск ----------
    def on_play(self):
        nick = self.nick.text().strip()
        if not re.fullmatch(r"[A-Za-z0-9_]{3,16}", nick):
            self.set_status("Ник: 3–16 символов, латиница, цифры и _", True)
            return
        l, m = self.cfg["loader"], self.cfg["version"]
        if self.cfg.get("visual") and m == VISUAL_MC and l == "fabric":
            self.set_busy(True)
            self.set_status("Проверка визуала…")
            w = VisualWorker("sync", int(self.cfg.get("visual_size", 0)))
            w.done.connect(self.on_visual_synced)
            self.keep(w)
            return
        if m == VISUAL_MC and not self.cfg.get("visual"):
            try:
                remove_visual()             # визуал выключен: убеждаемся, что его нет в папке
            except Exception as e:
                log(f"remove visual: {e}")
        self.go_play()

    def on_visual_synced(self, ok, err, size):
        self.set_busy(False)
        if not ok:
            self.set_status("Визуал: " + err, True)
            return
        if size:
            self.save(visual_size=size)
        self.go_play()

    def go_play(self):
        l, m = self.cfg["loader"], self.cfg["version"]
        if vid(l, m):
            self.set_busy(True)
            self.launch()
        else:
            self.start_install(l, m, True)

    def start_install(self, loader, mc, then_play):
        self.set_busy(True)
        self.pb.setRange(0, 1)
        self.pb.setValue(0)
        self.set_status(f"Скачивание {mc} ({LOADER_RU[loader]})…")
        self.iw = InstallWorker(loader, mc)
        self.iw.status.connect(lambda s: self.set_status(f"{mc}: {s}"))
        self.iw.progress.connect(lambda p, m: (self.pb.setRange(0, m), self.pb.setValue(min(p, m))))
        self.iw.done.connect(lambda ok, err: self.on_installed(ok, err, then_play))
        self.keep(self.iw)

    def on_installed(self, ok, err, then_play):
        self.refresh_all()
        if not ok:
            self.set_busy(False)
            self.set_status(err, True)
            return
        self.pb.setRange(0, 1)
        self.pb.setValue(1)
        if then_play:
            self.launch()
        else:
            self.set_busy(False)
            self.set_status("Версия скачана")

    def launch(self):
        l, mc, nick = self.cfg["loader"], self.cfg["version"], self.nick.text().strip()
        try:
            v = vid(l, mc)
            gdir = inst_dir(l, mc)
            gdir.mkdir(parents=True, exist_ok=True)
            opts = {"username": nick, "uuid": offline_uuid(nick), "token": "0", "launcherName": "Mcsv", "launcherVersion": "2.0",
                    "jvmArguments": [f"-Xmx{self.cfg['ram']}G", "-Xms1G"], "gameDirectory": str(gdir)}
            if legacy_java(v):
                opts["executablePath"] = mll.runtime.get_executable_path("jre-legacy", str(ROOT)) or "java"
            cmd = mll.command.get_minecraft_command(v, str(ROOT), opts)
            if cmd[0] == "java" and not shutil.which("java"):
                raise RuntimeError("Java не найдена. Удалите версию и скачайте её заново (вкладка «Версии»).")
            cmd[0] = pick_java(cmd[0], self.cfg.get("java", "javaw"))
            with open(LOG, "ab") as lf:
                lf.write(f"\n=== запуск {v} ({nick}), {Path(cmd[0]).name} ===\n".encode("utf-8"))
                self.proc = subprocess.Popen(cmd, cwd=str(gdir), stdout=lf, stderr=subprocess.STDOUT, creationflags=NOWIN)
        except Exception as e:
            self.set_busy(False)
            self.set_status(friendly(e), True)
            return
        self.set_status("Игра запущена. Приятной игры!")
        if self.cfg["hide"]:
            self.hide()
        self.timer.start(1000)

    def poll_game(self):
        code = self.proc.poll() if self.proc else 0
        if code is None:
            return
        self.timer.stop()
        self.show()
        self.set_busy(False)
        if code:
            self.set_status(f"Игра закрылась с ошибкой (код {code}). Лог: {LOG}", True)
        else:
            self.set_status("Игра закрыта")

    def closeEvent(self, e):
        for w in [self.iw, self.vw, self.mw] + list(self.ws):
            if w and w.isRunning():
                w.terminate()
                w.wait(2000)
        e.accept()


def main():
    ROOT.mkdir(parents=True, exist_ok=True)
    app = QApplication(sys.argv)
    app.setWindowIcon(QIcon(res("assets/app.ico")))
    T.update(THEMES.get(load_cfg().get("theme"), THEMES["Зелёный"]))
    app.setStyleSheet(build_qss(T))
    w = Main()
    w.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
