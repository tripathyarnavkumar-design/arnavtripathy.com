#!/usr/bin/env python3
"""Builds the website into _site/ from content/ (text), media/ (uploads),
templates/ (page layouts) and assets/ (styles and scripts).

Run:  python3 build.py            (BASE_PATH env var sets a sub-folder, e.g. /repo)
"""
import os, re, shutil, datetime, glob, hashlib
import yaml, markdown
from jinja2 import Environment, FileSystemLoader, select_autoescape
from markupsafe import Markup

ROOT = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(ROOT, '_site')
BASE = os.environ.get('BASE_PATH', '').rstrip('/')

NAV = [
    {'key': 'home', 'label': 'Home', 'url': '/'},
    {'key': 'about', 'label': 'About', 'url': '/about.html'},
    {'key': 'teaching', 'label': 'Teaching', 'url': '/teaching.html'},
    {'key': 'research', 'label': 'Research', 'url': '/research.html'},
    {'key': 'design', 'label': 'Design Projects', 'url': '/design.html'},
    {'key': 'art', 'label': 'Art & Craft', 'url': '/art.html'},
    {'key': 'tools', 'label': 'Tools', 'url': '/tools.html'},
]
# Project categories: key -> label on the filter button and on the small tag
CATEGORIES = {
    'uiux': {'chip': 'UI/UX', 'pill': 'UI/UX'},
    'data': {'chip': 'Data Visualization', 'pill': 'Data Viz'},
    'logo': {'chip': 'Logo Design', 'pill': 'Logo'},
    'pub': {'chip': 'Publication Design', 'pill': 'Publication'},
    'event': {'chip': 'Event Branding', 'pill': 'Event Branding'},
}


def drop_hidden(value):
    """Remove every list item marked 'hidden: true' (at any depth)."""
    if isinstance(value, dict):
        return {k: drop_hidden(v) for k, v in value.items()}
    if isinstance(value, list):
        return [drop_hidden(v) for v in value if not (isinstance(v, dict) and v.get('hidden'))]
    return value


def load_yaml(name):
    with open(os.path.join(ROOT, 'content', name), encoding='utf-8') as f:
        return drop_hidden(yaml.safe_load(f) or {})


def load_projects():
    items = []
    for path in sorted(glob.glob(os.path.join(ROOT, 'content', 'projects', '*.md'))):
        text = open(path, encoding='utf-8').read()
        m = re.match(r'^---\s*\n(.*?)\n---\s*\n?(.*)$', text, re.S)
        data = drop_hidden((yaml.safe_load(m.group(1)) if m else {}) or {})
        body = (m.group(2) if m else text).strip()
        if body and not data.get('description'):
            data['description'] = body
        if data.get('hidden'):
            continue
        slug = os.path.splitext(os.path.basename(path))[0]
        data['slug'] = slug
        data['url'] = f'design-{slug}.html'
        data['categories'] = [c for c in (data.get('categories') or []) if c]
        data['sections'] = data.get('sections') or []
        data['images'] = data.get('images') or []
        images = [i for i in data['images'] if i and i.get('image')]
        if data.get('thumbnail'):
            data['card_image'] = data['thumbnail']
            data['card_position'] = data.get('thumbnail_position') or ''
            data['card_zoom'] = data.get('thumbnail_zoom') or ''
        else:
            first = images[0] if images else {}
            data['card_image'] = first.get('image', '')
            data['card_position'] = first.get('position') or ''
            data['card_zoom'] = first.get('zoom') or ''
        items.append(data)
    items.sort(key=lambda p: (p.get('order') if p.get('order') is not None else 999, p['title'].lower()))
    return items


def image_ratio(path):
    """Width ÷ height of an uploaded image (1.5 if it can't be read)."""
    try:
        from PIL import Image
        with Image.open(os.path.join(ROOT, str(path).lstrip('/'))) as im:
            w, h = im.size
        return round(w / h, 4) if h else 1.5
    except Exception:
        return 1.5


def gallery_rows(shots):
    """Arrange any number of images into rows.
    The first image always gets a row of its own. With an even number of images (4 or more),
    the last one does too. The images in between go in pairs; three portrait images share a row."""
    n = len(shots)
    if n == 0:
        return []
    rows = [shots[:1]]
    last_alone = n % 2 == 0 and n > 2
    middle = shots[1:n - 1] if last_alone else shots[1:]
    i, m = 0, len(middle)
    portrait = lambda k: middle[k]['ratio'] < 1
    while i < m:
        left = m - i
        if left >= 3 and all(portrait(i + k) for k in range(3)) and left - 3 != 1:
            take = 3
        elif left >= 2:
            take = 2
        else:
            take = 1
        rows.append(middle[i:i + take]); i += take
    if last_alone:
        rows.append(shots[-1:])
    return rows


def art_layout(works):
    """Compose the Art & Craft collage into justified rows.

    Every row fills the full width, and all pictures in a row share the same top and
    bottom edge (each picture's width follows its proportions). Rows alternate between
    a few large pieces and more, smaller pieces, so the rhythm changes down the page
    while every edge stays aligned. A short last row is not stretched."""
    targets = [2.4, 3.4]                  # summed width÷height per row: feature row, then a lighter row
                                          # (keeps every row under ~520px tall on a laptop, so whole pieces fit on screen)
    rows, row, total, t = [], [], 0.0, 0
    for w in works:
        r = w['ratio']
        target = targets[t % 2]
        limit = target * (1.45 if len(row) == 1 else 1.2)   # a single piece would rather pair up
        if row and total + r > limit:
            rows.append(row); row, total = [], 0.0; t += 1
            target = targets[t % 2]
        row.append(w); total += r
        if total >= target:
            rows.append(row); row, total = [], 0.0; t += 1
    if row:
        rows.append(row)
    # Phones: rows of one or two pieces, each row edge to edge with equal heights
    flat = [w for row in rows for w in row]
    k = 0
    while k < len(flat):
        a = flat[k]
        b = flat[k + 1] if k + 1 < len(flat) else None
        if b is not None and a['ratio'] + b['ratio'] <= 2.6 and min(a['ratio'], b['ratio']) / (a['ratio'] + b['ratio']) >= 0.3:
            pair_sum = a['ratio'] + b['ratio']
            for w in (a, b):
                w['pn'], w['pf'] = 2, round(w['ratio'] / pair_sum, 4)
            k += 2
        else:
            a['pn'], a['pf'] = 1, (1 if a['ratio'] >= 1 else round(max(0.62, a['ratio'] + 0.12), 4))
            k += 1
    out = []
    for k, row in enumerate(rows):
        total = sum(w['ratio'] for w in row)
        last = k == len(rows) - 1
        out.append({'items': row, 'sum': round(total, 4),
                    # never stretch a row so few pieces become huge (also the last row when short)
                    'open': total < 1.5 or (last and total < targets[k % 2] * 0.8)})
    return out


def optimise_media(folder):
    """Shrink very large photos in the published copy (originals in media/ stay untouched)."""
    try:
        from PIL import Image
    except Exception:
        return
    for dirpath, _, files in os.walk(folder):
        for name in files:
            ext = name.lower().rsplit('.', 1)[-1]
            if ext not in ('jpg', 'jpeg', 'png', 'webp'):
                continue
            path = os.path.join(dirpath, name)
            try:
                with Image.open(path) as im:
                    if max(im.size) <= 2400:
                        continue
                    im.thumbnail((2400, 2400))
                    if ext in ('jpg', 'jpeg'):
                        im.convert('RGB').save(path, quality=84, optimize=True, progressive=True)
                    elif ext == 'png':
                        im.save(path, optimize=True)
                    else:
                        im.save(path, quality=84)
            except Exception:
                pass


def md(text):
    if not text:
        return Markup('')
    return Markup(markdown.markdown(str(text), extensions=['sane_lists']))


def mdinline(text):
    html = str(md(text)).strip()
    if html.startswith('<p>') and html.endswith('</p>') and html.count('<p>') == 1:
        html = html[3:-4]
    return Markup(html)


def url(path):
    if not path:
        return ''
    path = str(path)
    if re.match(r'^[a-z]+:', path) or path.startswith('//'):
        return path
    if not path.startswith('/'):
        path = '/' + path
    return BASE + path


def main():
    site = load_yaml('site.yml')
    # Nothing empty is ever shown: no "To add" reminders, no image placeholders
    site['show_prompts'] = False
    show = False
    projects = load_projects()
    for p in projects:
        p['sections_visible'] = [s for s in p['sections'] if s and s.get('heading') and (s.get('text') or (show and s.get('prompt')))]
        shots = [dict(i, ratio=image_ratio(i['image'])) for i in p['images'] if i and i.get('image')]
        p['gallery_rows'] = gallery_rows(shots)

    # Art collage on phones is two columns: a half-width work left alone on its row goes full width
    art = load_yaml('art.yml')
    works = [w for w in (art.get('works') or []) if w and w.get('image')]
    for w in works:
        w['ratio'] = image_ratio(w['image'])
    art['works'] = works
    art['rows'] = art_layout(works)

    env = Environment(loader=FileSystemLoader(os.path.join(ROOT, 'templates')),
                      autoescape=select_autoescape(['html']), trim_blocks=False, lstrip_blocks=False)
    env.filters.update(md=md, mdinline=mdinline, url=url)
    # Version tags on the stylesheet and script, so browsers fetch new copies after every change
    def ver(name):
        with open(os.path.join(ROOT, 'assets', name), 'rb') as f:
            return hashlib.md5(f.read()).hexdigest()[:8]
    asset_v = {'css': ver('styles.css'), 'js': ver('script.js')}
    hidden_pages = set(site.get('hidden_pages') or [])
    # A page with nothing to show stays out of the menu until content is added
    tools_data = load_yaml('tools.yml')
    if not works:
        hidden_pages.add('art')
    if not any(tools_data.get(k) for k in ('design', 'research', 'other')):
        hidden_pages.add('tools')
    # Menu labels can be renamed in Pages CMS (Site settings > Menu labels); empty keeps the default
    labels = site.get('menu_labels') or {}
    nav = [dict(n, label=str(labels.get(n['key']) or '').strip() or n['label'])
           for n in NAV if n['key'] not in hidden_pages]
    common = dict(site=site, asset_v=asset_v, nav=nav, base=BASE, categories=CATEGORIES,
                  year=datetime.date.today().year,
                  home=load_yaml('home.yml'), about=load_yaml('about.yml'),
                  teaching=load_yaml('teaching.yml'), research=load_yaml('research.yml'),
                  art=art, tools=tools_data,
                  projects=projects,
                  used_categories={c for p in projects for c in p['categories']})

    if os.path.isdir(OUT):
        shutil.rmtree(OUT)
    os.makedirs(OUT)

    def render(template, outfile, **ctx):
        if ctx.get('section') in hidden_pages:
            return
        html = env.get_template(template).render(**common, **ctx)
        with open(os.path.join(OUT, outfile), 'w', encoding='utf-8') as f:
            f.write(html)

    # Design projects shown on the home page, picked in Pages CMS (paths or slugs)
    by_slug = {p['slug']: p for p in projects}
    featured = []
    for ref in (common['home'].get('featured') or []):
        slug = os.path.splitext(os.path.basename(str(ref).strip()))[0]
        if slug in by_slug and by_slug[slug] not in featured:
            featured.append(by_slug[slug])
    name = site.get('name', '')
    render('index.html', 'index.html', section='home', featured=featured[:4], page_title=name,
           description=f'Portfolio of {name}: typography scholar, visual and interaction designer.')
    render('about.html', 'about.html', section='about', page_title='About',
           description=f'Education, work experience and awards of {name}.')
    render('teaching.html', 'teaching.html', section='teaching', page_title='Teaching',
           description=f'Teaching experience of {name}.')
    render('research.html', 'research.html', section='research', page_title='Research',
           description=f'Journal publications, conference publications and presentations of {name}.')
    render('design.html', 'design.html', section='design', page_title='Design Projects',
           description=f'UI/UX, data visualization, logo and publication design projects by {name}.')
    render('art.html', 'art.html', section='art', page_title='Art & Craft',
           description=f'Art and craft work by {name}.')
    render('tools.html', 'tools.html', section='tools', page_title='Tools',
           description=f'Web tools developed by {name} for design, research and other purposes.')
    render('404.html', '404.html', section='', page_title='Page not found',
           description='This page could not be found.', noindex=True)
    n = len(projects)
    for i, p in enumerate(projects):
        desc = re.sub(r'\s+', ' ', str(p.get('description') or '')).strip()
        render('project.html', p['url'], section='design', page_title=p['title'],
               description=(desc[:155] + '…') if len(desc) > 156 else desc,
               p=p, prev=projects[(i - 1) % n], next=projects[(i + 1) % n])

    shutil.copytree(os.path.join(ROOT, 'assets'), os.path.join(OUT, 'assets'))
    if os.path.isdir(os.path.join(ROOT, 'media')):
        shutil.copytree(os.path.join(ROOT, 'media'), os.path.join(OUT, 'media'),
                        ignore=shutil.ignore_patterns('.gitkeep'))
        optimise_media(os.path.join(OUT, 'media'))
    # Stand-alone web apps: apps/<name>/ is published as-is at /<name>/
    apps = os.path.join(ROOT, 'apps')
    if os.path.isdir(apps):
        for name in sorted(os.listdir(apps)):
            src = os.path.join(apps, name)
            if os.path.isdir(src):
                shutil.copytree(src, os.path.join(OUT, name))
    if os.path.exists(os.path.join(ROOT, 'CNAME')):
        shutil.copy(os.path.join(ROOT, 'CNAME'), OUT)
    open(os.path.join(OUT, '.nojekyll'), 'w').close()
    print(f"Built {len([f for f in os.listdir(OUT) if f.endswith('.html')])} pages into _site/")


if __name__ == '__main__':
    main()
