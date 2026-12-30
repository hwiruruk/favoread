"""새 책방 시안(bookstore/draft/)이 읽는 extra.json 을 만든다.

  libs  도서관 [이름, 시도, 시군구, 홈페이지]
  have  책 번호 → 그 책이 있는 도서관 번호들 (books.json 의 책만)
  solo  지금 사이트에서 한 사람만 읽은 책 12권의 번호

  python3 tools/build_bookstore_draft.py
"""
import collections, json, os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load(name):
    with open(os.path.join(ROOT, name), encoding='utf-8') as f:
        return json.load(f)


def shard(t):                           # build_library.py 의 shard 와 같다 (UTF-16 단위 합)
    raw = t.encode('utf-16-le')
    return sum(raw[i] + 256 * raw[i + 1] for i in range(0, len(raw), 2)) % 128


def main():
    db, libs = load('bookstore/books.json'), load('bookstore/library/libs.json')['libs']
    readers = collections.defaultdict(set)
    for name, c in load('data.json')['celebs'].items():
        for b in c['books']:
            readers[b['title']].add(name)
    parts, have = {}, []
    for b in db['books']:
        n = shard(b['t'])
        if n not in parts:
            parts[n] = load(f'bookstore/library/{n}.json')
        have.append(parts[n].get(b['t']) or [])
    solo = []
    for s in db['shelves']:
        mine = {i for page in s['pages'] for row in page for i, *_ in row['b']}
        ok = [i for i in mine if readers[db['books'][i]['t']] == {s['full']} and db['books'][i].get('b') and len(have[i]) >= 20]
        solo += sorted(ok, key=lambda i: (-len(have[i]), i))[:2]
    out = {'libs': [[x.strip() for x in l[:4]] for l in libs], 'have': have, 'solo': solo}
    with open(os.path.join(ROOT, 'bookstore/draft/extra.json'), 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, separators=(',', ':'))
    print('책', len(have), '도서관 있는 책', sum(map(bool, have)), '한 사람만', [db['books'][i]['t'] for i in solo])


if __name__ == '__main__':
    main()
