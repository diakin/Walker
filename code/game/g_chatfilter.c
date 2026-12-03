/*
===========================================================================
WALKER: the filter of the chat (03.12.2026).

Every message of a player passes it on the server (G_Say) before it goes to
the others: a bad word becomes stars of its length, the punctuation round it
stays. The words come from g_chatfilter_words.h, coded so the sources do not
show them openly (walker/tools/chatfilter_words.py shows and changes them).

A word of the message is looked at as small letters only: the digits and signs
that stand for letters (0 o, 1 i, 3 e, 4 a, 5 s, 7 t, @ a, $ s) are turned into
them, the dots, dashes and colour codes inside the word are dropped, and for
the roots repeated letters are taken once ("fuuuck"). An entry of the
dictionary is a root:
  A  anywhere in the word;
  S  at its start, or (the Russian roots on e, y) after a Russian prefix (za,
     ot, vy, pro, na, po ...);
  E  the whole word only (short words that are parts of good ones).
g_chatFilter 0 turns the filter off. The chat carries only Latin letters
(Quake turns the codes over 127 into dots), so the Russian words are there in
the Latin spelling.

This file is part of WALKER, based on the Quake III Arena source code
(GPL v2, see COPYING.txt).
===========================================================================
*/
#include "g_local.h"
#include "g_chatfilter_words.h"

#define CHATFILTER_WORD		64		// letters of a word looked at

static char		chatFilterList[CHATFILTER_WORDS_SIZE + 1];		// decoded: "K:root\n..."
static qboolean	chatFilterReady;

static const char *chatFilterPrefixes[] = {
	"", "za", "ot", "vy", "vi", "pro", "raz", "ras", "na", "po", "do", "u", "s", "ob", "pere", "pri",
	"pod", "nedo", "vz", "v", "nah", "zae", NULL
};

static int ChatFilter_Key( int index ) {
	return ( 0x3D + index * 29 + ( index >> 3 ) ) & 0xFF;		// the same in chatfilter_words.py
}

static void ChatFilter_Init( void ) {
	int		index;

	for ( index = 0; index < CHATFILTER_WORDS_SIZE; index++ ) {
		chatFilterList[index] = (char)( chatFilterWords[index] ^ ChatFilter_Key( index ) );
	}
	chatFilterList[CHATFILTER_WORDS_SIZE] = 0;
	chatFilterReady = qtrue;
}

// a character of the message as a letter of the word, 0 - not a letter
static char ChatFilter_Letter( char character ) {
	if ( character >= 'A' && character <= 'Z' ) {
		return character - 'A' + 'a';
	}
	if ( character >= 'a' && character <= 'z' ) {
		return character;
	}
	switch ( character ) {
	case '0':	return 'o';
	case '1':	return 'i';
	case '3':	return 'e';
	case '4':	return 'a';
	case '5':	return 's';
	case '7':	return 't';
	case '@':	return 'a';
	case '$':	return 's';
	}
	return 0;
}

static qboolean ChatFilter_StartsWith( const char *word, const char *start, int length ) {
	return !Q_strncmp( word, start, length );
}

static qboolean ChatFilter_Matches( const char *plain, const char *collapsed ) {
	const char	*entry = chatFilterList;

	while ( *entry ) {
		char		kind = entry[0], root[CHATFILTER_WORD];
		const char	*end = strchr( entry, '\n' );
		int			length;

		if ( !end ) {
			end = entry + strlen( entry );
		}
		length = end - entry - 2;
		if ( kind && entry[1] == ':' && length > 0 && length < CHATFILTER_WORD ) {
			memcpy( root, entry + 2, length );
			root[length] = 0;
			if ( kind == 'A' && strstr( collapsed, root ) ) {
				return qtrue;
			}
			if ( kind == 'E' && !strcmp( plain, root ) ) {
				return qtrue;
			}
			if ( kind == 'S' ) {
				int		prefix;

				// the prefixes are Russian: only for the Russian roots (e..., y...), so
				// "swanky" stays
				for ( prefix = 0; chatFilterPrefixes[prefix]; prefix++ ) {
					int		skip = strlen( chatFilterPrefixes[prefix] );

					if ( skip && root[0] != 'e' && root[0] != 'y' ) {
						break;
					}

					if ( ChatFilter_StartsWith( collapsed, chatFilterPrefixes[prefix], skip )
						&& ChatFilter_StartsWith( collapsed + skip, root, length ) ) {
						return qtrue;
					}
				}
			}
		}
		entry = *end ? end + 1 : end;
	}
	return qfalse;
}

/*
=================
G_ChatFilter

the bad words of a message as stars, in place
=================
*/
void G_ChatFilter( char *text ) {
	char	*cursor = text;

	if ( !g_chatFilter.integer || !text ) {
		return;
	}
	if ( !chatFilterReady ) {
		ChatFilter_Init();
	}
	while ( *cursor ) {
		char	*start, *end, *first = NULL, *last = NULL, *scan;
		char	plain[CHATFILTER_WORD], collapsed[CHATFILTER_WORD];
		int		plainLength = 0, collapsedLength = 0;

		while ( *cursor == ' ' ) {
			cursor++;
		}
		if ( !*cursor ) {
			break;
		}
		start = cursor;
		while ( *cursor && *cursor != ' ' ) {
			cursor++;
		}
		end = cursor;
		for ( scan = start; scan < end; scan++ ) {
			char	letter;

			if ( Q_IsColorString( scan ) ) {
				scan++;
				continue;
			}
			letter = ChatFilter_Letter( *scan );
			if ( !letter ) {
				continue;
			}
			if ( !first ) {
				first = scan;
			}
			last = scan;
			if ( plainLength < CHATFILTER_WORD - 1 ) {
				plain[plainLength++] = letter;
			}
			if ( collapsedLength < CHATFILTER_WORD - 1 && ( !collapsedLength || collapsed[collapsedLength - 1] != letter ) ) {
				collapsed[collapsedLength++] = letter;
			}
		}
		if ( !first ) {
			continue;
		}
		plain[plainLength] = 0;
		collapsed[collapsedLength] = 0;
		if ( ChatFilter_Matches( plain, collapsed ) ) {
			for ( scan = first; scan <= last; scan++ ) {
				*scan = '*';
			}
		}
	}
}
