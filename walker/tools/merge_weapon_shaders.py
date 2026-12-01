"""Слияние шейдеров оружия (01.12.2026).

python3 walker/tools/merge_weapon_shaders.py <walker_robots.shader пака> <запечённый walker_robots.shader> <вывод> [орудия...]

bake_weapons.py пишет блоки models/robotweapons/<орудие>_* только для запечённых моделей. Этот
скрипт заменяет в шейдере пака блоки тех орудий, что есть в запечённом файле (или только
перечисленных), остальные оставляет как были. Прежний вариант (/tmp/wpn/merge_weapons.py)
заменял все блоки оружия разом: при запекании части орудий шейдеры остальных пропадали
(так в 0.23.235 пропали OSA, TOPOR и TARAN - их модели рисовались без текстур).
"""
import re, sys


def blocks(text):
    """(имя, начало, конец) каждого блока models/robotweapons/..."""
    result = []
    for match in re.finditer(r'(?m)^(models/robotweapons/\S+)\s*\n\{', text):
        depth, cursor = 0, match.end() - 1
        while True:
            if text[cursor] == '{':
                depth += 1
            elif text[cursor] == '}':
                depth -= 1
                if depth == 0:
                    break
            cursor += 1
        end = cursor + 1
        while end < len(text) and text[end] in '\r\n':
            end += 1
        result.append((match.group(1), match.start(), end))
    return result


def weapon_of(name):
    """models/robotweapons/osa_barrel_metal -> osa"""
    return name.split('/')[-1].split('_')[0]


def main():
    pak_path, baked_path, out_path = sys.argv[1:4]
    pak_text = open(pak_path).read()
    baked_text = open(baked_path).read()
    baked = blocks(baked_text)
    weapons = set(sys.argv[4:]) or {weapon_of(name) for name, _, _ in baked}
    removed = 0
    for name, start, end in reversed(blocks(pak_text)):
        if weapon_of(name) in weapons:
            pak_text = pak_text[:start] + pak_text[end:]
            removed += 1
    new = [baked_text[start:end] for name, start, end in baked if weapon_of(name) in weapons]
    pak_text = pak_text.rstrip('\n') + '\n\n' + ''.join(block if block.endswith('\n\n') else block + '\n' for block in new)
    open(out_path, 'w', newline='\n').write(pak_text)
    kept = len([name for name, _, _ in blocks(pak_text)])
    print(f'weapons {sorted(weapons)}: removed {removed}, added {len(new)}, weapon blocks now {kept}')


if __name__ == '__main__':
    main()
