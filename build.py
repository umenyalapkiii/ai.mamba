#!/usr/bin/env python3
"""
Собирает данные сайта из папки works/.

Запуск:  python3 build.py

Читает каждую подпапку works/, вытаскивает info.txt и медиафайлы,
складывает все в projects.json — его читает сайт.
Если установлен ffmpeg, дополнительно делает постеры и легкие превью-петли.
"""

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).parent
WORKS = ROOT / "works"
OUT = ROOT / "projects.json"

VIDEO_EXT = {".mp4", ".mov", ".m4v", ".webm"}
PHOTO_EXT = {".jpg", ".jpeg", ".png", ".webp", ".avif"}

# синонимы ключей в info.txt — пиши как удобно, скрипт поймет
KEYS = {
    "title":    ["название", "заголовок", "title", "имя"],
    "title_en": ["название en", "en", "title en"],
    "sub":      ["подзаголовок", "подпись", "sub"],
    "sub_en":   ["подзаголовок en", "sub en"],
    "desc":     ["описание", "текст", "desc"],
    "desc_en":  ["описание en", "desc en"],
    # отклик на работу: лайки и репосты от бренда или артиста. В карточке
    # он выделен печатью — это единственное место, где говорит не автор
    "win":      ["достижение", "отклик", "win"],
    "win_en":   ["достижение en", "отклик en", "win en"],
    "role":     ["роль", "role"],
    "stack":    ["стек", "инструменты", "stack"],
    "year":     ["год", "year"],
    "client":   ["клиент", "заказчик", "client"],
    "category": ["категория", "раздел", "category"],
    "ratio":    ["формат", "пропорции", "ratio"],
    # куда смотреть при обрезке плитки: центр / верх / низ / «50% 22%»
    "focus":    ["фокус", "кадрирование", "focus"],
    # плитка на две колонки — для горизонтальных обложек
    "wide":     ["широкая", "wide"],
    # то же, но закреплена справа сверху: над ней ничего не встает
    "hero":     ["главная", "hero"],
    # номер колонки на широком экране — им доводится композиция
    "col":      ["колонка", "col"],
    # свое место в ленте на телефоне: там одна длинная лента, и порядок
    # просится другой, чем в композиции на широком экране
    "morder":   ["телефон", "порядок на телефоне", "mobile"],
    # своя пропорция на телефоне: горизонтальный кадр во всю ширину
    # экрана превращается в полосу, ему идет что-то поквадратнее
    "mratio":   ["формат на телефоне", "mratio"],
    # подпись на значке проигрывания, вида 0:38
    "dur":      ["длительность", "хронометраж", "duration"],
    # подпись на чипе слева вверху; по умолчанию берется из жанра
    "tag":      ["тег", "чип", "tag"],
    "tag_en":   ["тег en", "tag en"],
    # жанр для фильтра на главной: ad / music / fashion / cine / creative
    "genre":    ["жанр", "genre"],
    "link":     ["ссылка", "link", "url"],
}
LOOKUP = {alias: field for field, aliases in KEYS.items() for alias in aliases}

HAS_FFMPEG = shutil.which("ffmpeg") is not None


def parse_info(path: Path) -> dict:
    """Читает info.txt: строки вида «ключ: значение». Многострочное значение
    продолжается, пока строка не начнется с нового «ключ:»."""
    data, current = {}, None
    if not path.exists():
        return data
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.rstrip()
        # «ё» тут — часть класса символов, а не текст: если ключ в info.txt
        # все же напишется через «ё», строка должна прочитаться
        m = re.match(r"^\s*([A-Za-zА-Яа-яЁё ]{2,20}?)\s*:\s*(.*)$", line)
        key = LOOKUP.get(m.group(1).strip().lower()) if m else None
        if key:
            data[key] = m.group(2).strip()
            current = key
        elif current and line.strip():
            data[current] += "\n" + line.strip()
    return data


RHYTHM = ["4/5", "1/1", "3/4", "9/16", "4/5", "3/4", "1/1", "4/5"]


def probe_ar(path: Path) -> float | None:
    """Пропорция файла. По ней окно проекта принимает форму самого кадра:
    горизонтальный ролик разворачивается во всю ширину, вертикальный
    встает вертикально. Форма плитки тут ни при чем."""
    if path.suffix.lower() in PHOTO_EXT:
        try:
            from PIL import Image
            with Image.open(path) as im:
                return round(im.width / im.height, 4)
        except Exception:
            return None
    if not HAS_FFMPEG:
        return None
    try:
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-select_streams", "v:0",
             "-show_entries", "stream=width,height", "-of", "csv=p=0:s=x", str(path)],
            capture_output=True, text=True, timeout=20).stdout.strip()
        w, h = (int(v) for v in out.split("x")[:2])
        return round(w / h, 4) if h else None
    except Exception:
        return None


def probe_duration(video: Path) -> str:
    """Длительность ролика как 0:38 — ее печатает значок проигрывания."""
    if not HAS_FFMPEG:
        return ""
    try:
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "csv=p=0", str(video)],
            capture_output=True, text=True, timeout=20).stdout.strip()
        sec = round(float(out))
        return f"{sec // 60}:{sec % 60:02d}"
    except Exception:
        return ""


def make_poster(video: Path, dest: Path) -> bool:
    """Снимает кадр на 1-й секунде как постер для карточки."""
    if not HAS_FFMPEG or dest.exists():
        return dest.exists()
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", "1", "-i", str(video),
                    "-frames:v", "1", "-vf", "scale=1200:-2", str(dest)], timeout=120)
    return dest.exists()


def make_clip_poster(video: Path, dest: Path) -> bool:
    """Первый кадр ролика. Пока ролик качается, в ленте стоит он,
    а не черный прямоугольник — это особенно заметно на медленной сети."""
    if not HAS_FFMPEG:
        return False
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", "0.3", "-i", str(video),
                    "-frames:v", "1", "-vf", "scale=720:-2", "-q:v", "4", str(dest)], timeout=60)
    return dest.exists()


def make_preview(video: Path, dest: Path) -> bool:
    """Делает немую петлю 6 секунд, 720p — ее сайт крутит на наведение."""
    if not HAS_FFMPEG or dest.exists():
        return dest.exists()
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(video),
                    "-t", "6", "-an", "-vf", "scale=-2:720",
                    "-c:v", "libx264", "-crf", "30", "-preset", "slow",
                    "-movflags", "+faststart", str(dest)], timeout=600)
    return dest.exists()


# «ё» ниже — ключ таблицы, а не текст: без него слово с «ё» в имени папки
# потеряет букву в адресе
TRANSLIT = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "e", "ж": "zh",
    "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m", "н": "n", "о": "o",
    "п": "p", "р": "r", "с": "s", "т": "t", "у": "u", "ф": "f", "х": "h", "ц": "ts",
    "ч": "ch", "ш": "sh", "щ": "sch", "ъ": "", "ы": "y", "ь": "", "э": "e",
    "ю": "yu", "я": "ya",
}


def slugify(name: str) -> str:
    """Имя папки → адрес страницы. Кириллицу переводит в латиницу,
    чтобы ссылка вида /work/nochnaya-scena/ читалась и не ломалась."""
    name = re.sub(r"^\d+[-_. ]*", "", name).lower()
    name = "".join(TRANSLIT.get(ch, ch) for ch in name)
    return re.sub(r"[^a-z0-9]+", "-", name).strip("-")


# обложку и петлю можно положить руками — так кадр выбираешь ты, а не ffmpeg
COVER_NAMES = {"cover", "обложка", "poster", "постер"}
PREVIEW_NAMES = {"preview", "превью", "loop", "петля"}


def pick(folder: Path, names: set, exts: set) -> Path | None:
    return next((p for p in sorted(folder.iterdir())
                 if p.is_file() and p.stem.lower() in names and p.suffix.lower() in exts), None)


def rel(p: Path) -> str:
    return p.relative_to(ROOT).as_posix()


YES = {"да", "yes", "true", "1", "+"}


def collect(folder: Path, idx: int = 0) -> dict | None:
    info = parse_info(folder / "info.txt")
    cover = pick(folder, COVER_NAMES, PHOTO_EXT)
    manual_preview = pick(folder, PREVIEW_NAMES, VIDEO_EXT)
    # английские версии: cover-en.webp и video-en.mp4. Их берет страница /en/,
    # в серию кадров они не попадают — иначе второй ролик превратил бы
    # карточку в карусель
    cover_en = pick(folder, {n + "-en" for n in COVER_NAMES}, PHOTO_EXT)
    video_en = pick(folder, {"video-en", "видео-en"}, VIDEO_EXT)
    # обложка и петля — служебные файлы, в серию кадров они не попадают
    skip = {p.name for p in (cover, manual_preview, cover_en, video_en) if p}
    media = sorted(p for p in folder.iterdir()
                   if p.is_file() and not p.name.startswith((".", "_"))
                   and p.name not in skip
                   and "preview" not in p.stem and "poster" not in p.stem)
    videos = [p for p in media if p.suffix.lower() in VIDEO_EXT]
    photos = [p for p in media if p.suffix.lower() in PHOTO_EXT]

    if not videos and not photos and not info:
        return None

    slug = slugify(folder.name) or f"project-{abs(hash(folder.name)) % 10000}"

    project = {
        "slug": slug,
        "folder": rel(folder),
        "type": "video" if videos else "photos",
        "title": info.get("title") or folder.name,
        "sub": info.get("sub", ""),
        "desc": info.get("desc", ""),
        "win": info.get("win", ""),
        "role": info.get("role", ""),
        "stack": info.get("stack", ""),
        "year": info.get("year", ""),
        "client": info.get("client", ""),
        "category": info.get("category", ""),
        # ключ фильтра на главной: ad / music / fashion / cine / creative.
        # Жанров может быть несколько через запятую — реклама нередко
        # одновременно и фэшн, и работа должна быть в обоих разделах
        "genre": info.get("genre", ""),
        "genres": [g.strip() for g in re.split(r"[,/·]", info.get("genre", "")) if g.strip()],
        "tag": info.get("tag", ""),
        "tag_en": info.get("tag_en", ""),
        # object-position обложки: кадр обрезается под плитку, а не наоборот
        "focus": info.get("focus", ""),
        "wide": info.get("wide", "").strip().lower() in YES or info.get("wide", "").strip().isdigit(),
        # сколько колонок занимает широкая плитка на полном экране; по умолчанию две
        "wspan": int(info["wide"].strip()) if info.get("wide", "").strip().isdigit() else 0,
        "hero": info.get("hero", "").strip().lower() in YES,
        "col": info.get("col", "").strip(),
        "morder": info.get("morder", "").strip(),
        "mratio": info.get("mratio", "").strip(),
        "link": info.get("link", ""),
        "en": {k[:-3]: info[k] for k in ("title_en", "sub_en", "desc_en", "win_en") if k in info},
        "photos": [rel(p) for p in photos],
        "photosAr": [probe_ar(p) for p in photos],
        "hasCase": (folder / "case.md").exists(),
    }

    if videos:
        main = videos[0]
        project["video"] = rel(main)
        # несколько роликов в папке — это серия: в карточке они идут каруселью
        project["videoAr"] = probe_ar(main)
        if len(videos) > 1:
            project["clips"] = [rel(v) for v in videos]
            project["clipsAr"] = [probe_ar(v) for v in videos]
            posters = []
            for n, v in enumerate(videos, 1):
                dest = folder / f"_kadr-{n:02d}.jpg"
                posters.append(rel(dest) if make_clip_poster(v, dest) else "")
            project["clipPosters"] = posters
        if manual_preview:
            project["preview"] = rel(manual_preview)
        elif make_preview(main, folder / "_preview.mp4"):
            project["preview"] = rel(folder / "_preview.mp4")
        # случайный кадр из видео — последнее средство: руками положенная
        # картинка всегда лучше того, что выхватит ffmpeg на первой секунде
        if cover:
            project["poster"] = rel(cover)
        elif photos:
            project["poster"] = rel(photos[0])
        elif make_poster(main, folder / "_poster.jpg"):
            project["poster"] = rel(folder / "_poster.jpg")
    elif cover:
        project["poster"] = rel(cover)
    elif photos:
        project["poster"] = rel(photos[0])

    if "poster" in project:
        project["posterAr"] = probe_ar(ROOT / project["poster"])

    if videos:
        project["dur"] = info.get("dur") or probe_duration(ROOT / project["video"])

    # живая обложка: слои поверх кадра, пока на плитку не навели курсор.
    # Описаны в _live.json рядом с работой: шум, сдвиг оттенка, вращение,
    # пульс, покачивание, моргание. Координаты — в пикселях обложки
    live = folder / "_live.json"
    if live.exists():
        cfg = json.loads(live.read_text(encoding="utf-8"))
        for part in cfg.get("parts", []):
            for k in ("src", "mask"):
                if part.get(k):
                    part[k] = rel(folder / part[k])
            for layer in part.get("layers", []):     # слои внутри одной части (мяч)
                if layer.get("src"):
                    layer["src"] = rel(folder / layer["src"])
        # «top» — слои поверх темной подложки под подписью (надпись на обложке)
        for part in cfg.get("top", []):
            if part.get("src"):
                part["src"] = rel(folder / part["src"])
        project["live"] = cfg

    if cover_en:
        project["en"]["poster"] = rel(cover_en)
        project["en"]["posterAr"] = probe_ar(cover_en)
    if video_en:
        project["en"]["video"] = rel(video_en)
        project["en"]["videoAr"] = probe_ar(video_en)

    # Метка версии к адресам роликов и обложек: файл заменили под тем же
    # именем — адрес меняется, и браузер не показывает старую копию из памяти
    for k in ("video", "preview", "poster"):
        if project.get(k):
            mt = int((ROOT / project[k]).stat().st_mtime)
            project[k] = f"{project[k]}?v={mt}"
    if project["en"].get("video"):
        project["en"]["video"] += f"?v={int((ROOT / project['en']['video']).stat().st_mtime)}"
    if project["en"].get("poster"):
        project["en"]["poster"] += f"?v={int((ROOT / project['en']['poster']).stat().st_mtime)}"

    # Пропорцию задает СЕТКА, а не файл: плитки должны быть разной высоты,
    # иначе галерея выглядит как таблица. Обложку под плитку подрезает
    # браузер (object-fit), а куда смотреть при обрезке — ключ «фокус».
    project["ratio"] = info.get("ratio") or RHYTHM[idx % len(RHYTHM)]
    return project


def main() -> int:
    if not WORKS.exists():
        print("нет папки works/ — создай ее и положи туда проекты")
        return 1

    folders = sorted(p for p in WORKS.iterdir()
                     if p.is_dir() and not p.name.startswith((".", "_")))
    projects = [pr for pr in (collect(f, i) for i, f in enumerate(folders)) if pr]

    OUT.write_text(json.dumps(projects, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"\nсобрано проектов: {len(projects)}\n")
    for p in projects:
        flags = []
        if p.get("clips"):
            flags.append(f"роликов: {len(p['clips'])}")
        if p.get("preview"):
            flags.append("превью")
        if p.get("hero"):
            flags.append("главная")
        elif p.get("wide"):
            flags.append("широкая")
        if p["hasCase"]:
            flags.append("кейс-страница")
        if not p["desc"]:
            flags.append("!нет описания")
        print(f"  {p['ratio']:>5}  {p['title'][:34]:34} {' · '.join(flags)}")

    if not HAS_FFMPEG:
        print("\nffmpeg не установлен — постеры и легкие превью не сделаны.")
        print("поставить:  brew install ffmpeg")
        print("без него положи в папку проекта cover.webp и preview.mp4 вручную.")
    print(f"\nзаписано в {OUT.name}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
