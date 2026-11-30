/* Проверка тембра и ограничителя звука (WALKER, 30.11.2026).

Собирается скриптом sound_tone_test.sh: кусок code/client/snd_mix.c между TONE-CORE-BEGIN и
TONE-CORE-END (новый) или код тембра до 30.11.2026 из git (-DOLD) включается сюда как есть.
Смесь - шаги (wav 22050 Гц) с перекрытием, громкость канала и s_volume как в микшере.
Смесь считается дважды: один раз подряд и так, как это делает игра (S_GetSoundtime каждый
кадр ставит s_paintedtime = s_soundtime + 0.05 с, кусок до s_soundtime + 0.2 с смешивается
заново, кадр 8..32 мс). Печатает пик, число срезанных отсчётов (32767) и наибольшую разницу
двух расчётов: у правильного фильтра она 0.

usage: sound_tone_test <wav> <bass dB> <treble dB> <s_volume> <громкость канала 0..255> [шаг событий]
*/
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
typedef int qboolean; enum { qfalse, qtrue };
#ifndef M_PI
#define M_PI 3.14159265358979323846
#endif
typedef struct { int left, right; } portable_samplepair_t;
typedef struct { float value; } cvar_t;
struct { int speed; } dma;
#define PAINTBUFFER_SIZE 4096
portable_samplepair_t paintbuffer[PAINTBUFFER_SIZE];
int s_paintedtime;
cvar_t bassVar, trebleVar; cvar_t *s_bass = &bassVar, *s_treble = &trebleVar;
#ifdef OLD
#include "core_old.c"	// до 30.11.2026 (sound_tone_test.sh берёт из git)
#define PROCESS(count) S_ToneControl( count )
#else
#include "core_new.c"
#define PROCESS(count) S_ToneProcess( paintbuffer, s_paintedtime, count, S_ToneClamp( s_bass->value ), S_ToneClamp( s_treble->value ), dma.speed )
#endif

static short *wav; static int wavLen;
static void loadwav( const char *path ) {
	FILE *f = fopen( path, "rb" ); fseek( f, 0, SEEK_END ); long size = ftell( f ); fseek( f, 0, SEEK_SET );
	unsigned char *data = malloc( size ); fread( data, 1, size, f ); fclose( f );
	long pos = 12;
	while ( pos < size ) { int chunk = *(int *)( data + pos + 4 ); if ( !memcmp( data + pos, "data", 4 ) ) { wav = (short *)( data + pos + 8 ); wavLen = chunk / 2; return; } pos += 8 + chunk; }
}
#define TOTAL ( 22050 * 12 )
#define EVENTS 64
static int eventStart[EVENTS], eventVol[EVENTS], events;
static int snd_vol;
static void paint( int start, int count ) {
	int i, e;
	for ( i = 0; i < count; i++ ) {
		int t = start + i, left = 0;
		for ( e = 0; e < events; e++ ) {
			int k = t - eventStart[e];
			if ( k >= 0 && k < wavLen ) left += ( wav[k] * eventVol[e] * snd_vol ) >> 8;
		}
		paintbuffer[i].left = paintbuffer[i].right = left;
	}
}
static short outRef[TOTAL], outRep[TOTAL];
static short clamp16( int v ) { v >>= 8; return v > 32767 ? 32767 : v < -32768 ? -32768 : v; }
static void render( short *out, int repaint ) {
	int soundtime = 0, start, end;
	s_paintedtime = 0;
	srand( 7 );
	if ( !repaint ) {
		while ( s_paintedtime < TOTAL ) {
			end = s_paintedtime + PAINTBUFFER_SIZE; if ( end > TOTAL ) end = TOTAL;
			paint( s_paintedtime, end - s_paintedtime ); PROCESS( end - s_paintedtime );
			for ( int i = 0; i < end - s_paintedtime; i++ ) out[s_paintedtime + i] = clamp16( paintbuffer[i].left );
			s_paintedtime = end;
		}
		return;
	}
	while ( soundtime < TOTAL ) {
		int endtime;
		s_paintedtime = soundtime + (int)( 0.05f * dma.speed );
		endtime = soundtime + (int)( 0.2f * dma.speed ); if ( endtime > TOTAL ) endtime = TOTAL;
		while ( s_paintedtime < endtime ) {
			end = endtime; if ( end - s_paintedtime > PAINTBUFFER_SIZE ) end = s_paintedtime + PAINTBUFFER_SIZE;
			paint( s_paintedtime, end - s_paintedtime ); PROCESS( end - s_paintedtime );
			for ( int i = 0; i < end - s_paintedtime; i++ ) out[s_paintedtime + i] = clamp16( paintbuffer[i].left );
			s_paintedtime = end;
		}
		soundtime += ( 8 + rand() % 25 ) * dma.speed / 1000;		// кадр 8..32 мс
	}
}
int main( int argc, char **argv ) {
	float bass = atof( argv[2] ), treble = atof( argv[3] ), volume = atof( argv[4] ); int stepVol = atoi( argv[5] );
	loadwav( argv[1] ); dma.speed = 22050; snd_vol = (int)( volume * 255 );
	for ( events = 0; events < 26; events++ ) { eventStart[events] = events * ( argc > 6 ? atoi( argv[6] ) : 9500 ) + ( events & 1 ) * 1200; eventVol[events] = ( events % 3 == 2 ) ? stepVol / 2 : stepVol; }
	bassVar.value = bass; trebleVar.value = treble;
	render( outRef, 0 );
#ifdef OLD
	memset( &s_bassFilter, 0, sizeof( s_bassFilter ) ); memset( &s_trebleFilter, 0, sizeof( s_trebleFilter ) ); s_toneBass = s_toneTreble = 0; s_toneSpeed = 0;
#else
	toneProcessedEnd = -1; toneBassDb = -100;
#endif
	render( outRep, 1 );
	int maxDiff = 0, clip = 0, peak = 0, jump = 0;
	for ( int t = 22050; t < TOTAL; t++ ) {
		int d = abs( outRep[t] - outRef[t] ); if ( d > maxDiff ) maxDiff = d;
		if ( abs( outRep[t] ) >= 32767 ) clip++;
		if ( abs( outRep[t] ) > peak ) peak = abs( outRep[t] );
	}
	printf( "bass %+5.0f treble %+5.0f vol %.1f step %3d: peak %5d clipped %6d  repaint-vs-single max diff %5d\n", bass, treble, volume, stepVol, peak, clip, maxDiff );
	return 0;
}
