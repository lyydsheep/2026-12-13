import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import urlopen

BASE = 'https://game.gtimg.cn/images/amside/ide_timer/'
URLS = {key: f'{BASE}589094_oscard_new_{n}.js' for n, key in (
    (1, 'heroCards'), (2, 'effectCards'), (4, 'equipCards'), (8, 'talentCards'), (16, 'lords'))}
URLS['teams'] = BASE + '598252_oslineupbyrecommend_pro_1.js'


def require(condition, explanation):
    if not condition:
        raise ValueError(explanation)


def label(value):
    require(isinstance(value, str) and value.strip() == value and value and
            not re.search(r'[\x00-\x1f<>|]', value), f'名称或标签无效 {value!r}')
    return value


def digest(data):
    return hashlib.sha256(data).hexdigest()


def load_catalog(folder):
    manifest = json.loads((folder / 'manifest.json').read_bytes())
    label(manifest['version'])
    hashes, cards, teams = {}, {}, {}
    for kind in URLS:
        raw = (folder / f'{kind}.json').read_bytes()
        hashes[kind] = digest(raw)
        body = json.loads(raw)
        rows = body if kind == 'teams' else body[kind]
        require(isinstance(rows, list) and rows, f'{kind} 数据为空')
        for row in rows:
            name = label(row['name'])
            if kind == 'teams':
                key = label(row['key'])
                require(key not in teams and row['heroList'], f'阵容无效 {key}')
                for member in row['heroList']:
                    require(type(member['id']) is int, f'攻略 {key} 英雄 ID 必须是整数')
                    hero = cards.get(('heroCards', member['id']))
                    require(hero and hero['name'] == member['name'], f'攻略 {key} 英雄映射冲突')
                teams[key] = row
            else:
                uid = row['lordId' if kind == 'lords' else 'id']
                require(type(uid) is int and uid > 0 and (kind, uid) not in cards,
                        f'{kind} ID 重复或无效 {name}')
                cards[kind, uid] = row
    require(hashes == manifest['sha256'], '官方快照摘要不匹配')
    return manifest, hashes, cards, teams


def fetch(folder, version):
    require(not folder.exists(), f'目标已存在，请使用新的快照目录 {folder}')
    folder.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=folder.parent) as tmp:
        stage = Path(tmp)
        manifest = {'version': label(version), 'fetched': datetime.now(timezone.utc).isoformat(),
                    'urls': URLS, 'sha256': {}}
        for kind, url in URLS.items():
            with urlopen(url, timeout=25) as response:
                raw = response.read(16_000_001)
            require(len(raw) <= 16_000_000, f'{kind} 超过文件大小上限')
            (stage / f'{kind}.json').write_bytes(raw)
            manifest['sha256'][kind] = digest(raw)
        (stage / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
        _, _, cards, teams = load_catalog(stage)
        stage.rename(folder)
    print(f'{folder} 已保存 {len(cards)} 条卡牌与棋手记录、{len(teams)} 份攻略')
