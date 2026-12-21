"""Resolve mobile report portraits without modifying cached or historical data."""
from functools import wraps
from inspect import signature
from contextlib import nullcontext

from sqlalchemy import text
from api_module.database import SessionLocal


def _id(value):
    digits = str(value or '')
    return int(digits) if digits.isdecimal() and len(digits) <= 18 else None


def _photo(url):
    if isinstance(url, str) and url.strip() and 'placeholder' not in url.lower():
        return url.strip()
    return None


def resolve_portraits(data, db=None):
    players, coaches = {}, {}
    # Keep object references until we copy just the branches with changed photos.
    def visit(node, parent=''):
        if isinstance(node, list):
            for item in node:
                visit(item, parent)
        elif isinstance(node, dict):
            if parent == 'coaches':
                coaches[id(node)] = (node, 'image_path', _id(node.get('id')),
                                     node.get('display_name') or node.get('name'))
                return
            for name, image, ident in (('coachName', 'coachImageUrl', 'coachId'),
                                       ('coach_name', 'coach_image_url', 'coach_id')):
                if node.get(name) or node.get(ident):
                    coaches[id(node)] = (node, image, _id(node.get(ident)), node.get(name))
            pid = _id(node.get('player_id') or node.get('playerId'))
            if pid:
                for key in ('player_image_url', 'playerImageUrl', 'imageUrl', 'image_url'):
                    if key in node or (key == 'player_image_url' and parent == 'lineups'):
                        players[id(node)] = (node, key, pid)
                        break
            for key, child in node.items():
                if isinstance(child, (list, dict)):
                    visit(child, key)

    visit(data)
    if not players and not coaches:
        return data
    changes = {}

    def set_url(row, field, url):
        if row.get(field) != url:
            changes.setdefault(id(row), {})[field] = url

    with (nullcontext(db) if db is not None else SessionLocal()) as session:
        if players:
            ids = list({pid for _, _, pid in players.values()})
            urls = dict(session.execute(text("""
                SELECT player_id, image_url FROM enterprise_player_portraits
                WHERE player_id = ANY(CAST(:ids AS bigint[])) AND image_status='available'
            """), {'ids': ids}).all())
            for row, key, pid in players.values():
                set_url(row, key, urls.get(pid) or _photo(row.get(key)))
        if coaches:
            ids = {cid for _, _, cid, _ in coaches.values() if cid}
            # Old saved cards sometimes only contain a name. Never guess between namesakes.
            names = {name.strip() for _, _, cid, name in coaches.values() if not cid and name}
            rows = session.execute(text("""
                SELECT coach_id, coach_name, CASE WHEN image_status='available' THEN image_url END,
                       custom_image_url FROM enterprise_coach_images
                WHERE coach_id = ANY(CAST(:ids AS bigint[]))
                   OR coach_name = ANY(CAST(:names AS text[]))
            """), {'ids': list(ids), 'names': list(names)})
            by_id, by_name = {}, {}
            for cid, name, official, custom in rows:
                by_id[cid] = (_photo(official), _photo(custom))
                by_name[name] = None if name in by_name else by_id[cid]
            for row, key, cid, name in coaches.values():
                found = by_id.get(cid) if cid else by_name.get((name or '').strip())
                official, alternate = found or (None, None)
                set_url(row, key, _photo(row.get(key)) or official or alternate)

    def apply(node):
        if isinstance(node, list):
            return [apply(child) for child in node]
        if isinstance(node, dict):
            updated = {key: apply(val) if isinstance(val, (dict, list)) else val for key, val in node.items()}
            updated.update(changes.get(id(node), {}))
            return updated
        return node

    return apply(data) if changes else data


def with_portraits(handler):
    params = signature(handler, eval_str=True)

    @wraps(handler)
    def wrapped(*args, **kwargs):
        db = params.bind(*args, **kwargs).arguments.get('db')
        return resolve_portraits(handler(*args, **kwargs), db)

    wrapped.__signature__ = params
    return wrapped
