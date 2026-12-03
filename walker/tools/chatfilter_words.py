#!/usr/bin/env python3
"""WALKER 03.12.2026: the dictionary of the chat filter (code/game/g_chatfilter.c).

The words are kept in code/game/g_chatfilter_words.h coded (XOR with a key that changes
along the text), so the repository does not show them openly. This tool decodes and
writes that file; the plain list exists only on the screen or in a file you give it.

An entry is KIND:root, the root in small Latin letters:
  A  anywhere in a word ("pre<root>ed" too)
  S  at the start of a word, also after a Russian prefix (za, ot, vy, pro, na, po ...)
  E  the whole word only (short words that are parts of good ones)

  chatfilter_words.py show                 the entries, one a line
  chatfilter_words.py add A root [S root]  add entries
  chatfilter_words.py remove root ...      remove entries
  chatfilter_words.py import FILE          replace all by the entries of FILE ('-': stdin)
"""
import os
import sys

HEADER = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'code', 'game', 'g_chatfilter_words.h')


def key(index):
    # the same in g_chatfilter.c (ChatFilter_Key)
    return (0x3D + index * 29 + (index >> 3)) & 0xFF


def encode(text):
    return bytes(byte ^ key(index) for index, byte in enumerate(text.encode('ascii')))


def decode(data):
    return bytes(byte ^ key(index) for index, byte in enumerate(data)).decode('ascii')


def read_entries():
    if not os.path.exists(HEADER):
        return []
    data = []
    inside = False
    for line in open(HEADER):
        if '{' in line:
            inside = True
            continue
        if inside and '}' in line:
            break
        if inside:
            data += [int(part, 16) for part in line.replace(',', ' ').split()]
    return [entry for entry in decode(bytes(data)).split('\n') if entry]


def check(entry):
    kind, _, root = entry.partition(':')
    if kind not in ('A', 'S', 'E') or not root.isalpha() or not root.islower() or not root.isascii():
        sys.exit('bad entry: %r (KIND:root, KIND A/S/E, small Latin letters)' % entry)
    return entry


def write_entries(entries):
    entries = sorted(set(check(entry) for entry in entries))
    data = encode('\n'.join(entries) + '\n')
    lines = []
    for start in range(0, len(data), 16):
        lines.append('\t' + ', '.join('0x%02x' % byte for byte in data[start:start + 16]) + ',')
    with open(HEADER, 'w', newline='\n') as out:
        out.write('// WALKER 03.12.2026: the words of the chat filter, coded (walker/tools/chatfilter_words.py\n')
        out.write('// shows and changes them; g_chatfilter.c decodes them at the first message)\n')
        out.write('#define CHATFILTER_WORDS_SIZE %d\n' % len(data))
        out.write('static const unsigned char chatFilterWords[CHATFILTER_WORDS_SIZE] = {\n')
        out.write('\n'.join(lines) + '\n};\n')
    print('%d entries -> %s' % (len(entries), os.path.normpath(HEADER)))


def main(arguments):
    if not arguments or arguments[0] == 'show':
        for entry in read_entries():
            print(entry)
        return
    command, rest = arguments[0], arguments[1:]
    entries = read_entries()
    if command == 'add':
        if len(rest) % 2:
            sys.exit('add KIND root [KIND root ...]')
        entries += ['%s:%s' % (rest[index].upper(), rest[index + 1].lower()) for index in range(0, len(rest), 2)]
    elif command == 'remove':
        gone = set(word.lower() for word in rest)
        entries = [entry for entry in entries if entry.partition(':')[2] not in gone]
    elif command == 'import':
        source = sys.stdin if rest[:1] == ['-'] else open(rest[0])
        entries = [line.strip() for line in source if line.strip()]
    else:
        sys.exit(__doc__)
    write_entries(entries)


if __name__ == '__main__':
    main(sys.argv[1:])
