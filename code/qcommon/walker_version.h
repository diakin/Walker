/*
WALKER 30.11.2026: the version in the window title and the console.

WALKER_VERSION (game/q_shared.h) is changed by hand for a notable release. The build number
and the date come from Makefile.mingw: it writes walker_build.inc in the code folder (the
number of commits of the repository and the date of the last one, `git rev-list --count HEAD`,
`git log -1`) and rewrites it only when they change, so only the files that show the version
are rebuilt. Without git or without that file: build 0, no date.
Title: "Walker ver 0.23.221 (30.11.2026)".
*/
#ifndef WALKER_VERSION_H
#define WALKER_VERSION_H

#if defined( __has_include )
#if __has_include( "../walker_build.inc" )		/* the code folder: next to this folder */
#include "../walker_build.inc"
#endif
#endif

#ifndef WALKER_BUILD
#define WALKER_BUILD	"0"
#endif
#ifndef WALKER_DATE
#define WALKER_DATE		"-"
#endif

#define WALKER_TITLE	"Walker ver " WALKER_VERSION "." WALKER_BUILD " (" WALKER_DATE ")"

#endif
