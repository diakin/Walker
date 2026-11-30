/*
===========================================================================
Copyright (C) 1999-2005 Id Software, Inc.

This file is part of Quake III Arena source code.

Quake III Arena source code is free software; you can redistribute it
and/or modify it under the terms of the GNU General Public License as
published by the Free Software Foundation; either version 2 of the License,
or (at your option) any later version.

Quake III Arena source code is distributed in the hope that it will be
useful, but WITHOUT ANY WARRANTY; without even the implied warranty of
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
GNU General Public License for more details.

You should have received a copy of the GNU General Public License
along with Foobar; if not, write to the Free Software
Foundation, Inc., 51 Franklin St, Fifth Floor, Boston, MA  02110-1301  USA
===========================================================================
*/
// snd_mix.c -- portable code to mix sounds for snd_dma.c

#include "snd_local.h"

static portable_samplepair_t paintbuffer[PAINTBUFFER_SIZE];
static int snd_vol;

// bk001119 - these not static, required by unix/snd_mixa.s
int*     snd_p;  
int      snd_linear_count;
short*   snd_out;

#if !( (defined __linux__ || defined __FreeBSD__ ) && (defined __i386__) ) // rb010123
#if	!id386

void S_WriteLinearBlastStereo16 (void)
{
	int		i;
	int		val;

	for (i=0 ; i<snd_linear_count ; i+=2)
	{
		val = snd_p[i]>>8;
		if (val > 0x7fff)
			snd_out[i] = 0x7fff;
		else if (val < -32768)
			snd_out[i] = -32768;
		else
			snd_out[i] = val;

		val = snd_p[i+1]>>8;
		if (val > 0x7fff)
			snd_out[i+1] = 0x7fff;
		else if (val < -32768)
			snd_out[i+1] = -32768;
		else
			snd_out[i+1] = val;
	}
}
#else

__declspec( naked ) void S_WriteLinearBlastStereo16 (void)
{
	__asm {

 push edi
 push ebx
 mov ecx,ds:dword ptr[snd_linear_count]
 mov ebx,ds:dword ptr[snd_p]
 mov edi,ds:dword ptr[snd_out]
LWLBLoopTop:
 mov eax,ds:dword ptr[-8+ebx+ecx*4]
 sar eax,8
 cmp eax,07FFFh
 jg LClampHigh
 cmp eax,0FFFF8000h
 jnl LClampDone
 mov eax,0FFFF8000h
 jmp LClampDone
LClampHigh:
 mov eax,07FFFh
LClampDone:
 mov edx,ds:dword ptr[-4+ebx+ecx*4]
 sar edx,8
 cmp edx,07FFFh
 jg LClampHigh2
 cmp edx,0FFFF8000h
 jnl LClampDone2
 mov edx,0FFFF8000h
 jmp LClampDone2
LClampHigh2:
 mov edx,07FFFh
LClampDone2:
 shl edx,16
 and eax,0FFFFh
 or edx,eax
 mov ds:dword ptr[-4+edi+ecx*2],edx
 sub ecx,2
 jnz LWLBLoopTop
 pop ebx
 pop edi
 ret
	}
}

#endif
#else
// forward declare, implementation somewhere else
void S_WriteLinearBlastStereo16 (void);
#endif

void S_TransferStereo16 (unsigned long *pbuf, int endtime)
{
	int		lpos;
	int		ls_paintedtime;
	
	snd_p = (int *) paintbuffer;
	ls_paintedtime = s_paintedtime;

	while (ls_paintedtime < endtime)
	{
	// handle recirculating buffer issues
		lpos = ls_paintedtime & ((dma.samples>>1)-1);

		snd_out = (short *) pbuf + (lpos<<1);

		snd_linear_count = (dma.samples>>1) - lpos;
		if (ls_paintedtime + snd_linear_count > endtime)
			snd_linear_count = endtime - ls_paintedtime;

		snd_linear_count <<= 1;

	// write a linear blast of samples
		S_WriteLinearBlastStereo16 ();

		snd_p += snd_linear_count;
		ls_paintedtime += (snd_linear_count>>1);
	}
}

/*
===================
S_TransferPaintBuffer

===================
*/
void S_TransferPaintBuffer(int endtime)
{
	int 	out_idx;
	int 	count;
	int 	out_mask;
	int 	*p;
	int 	step;
	int		val;
	unsigned long *pbuf;

	pbuf = (unsigned long *)dma.buffer;


	if ( s_testsound->integer ) {
		int		i;
		int		count;

		// write a fixed sine wave
		count = (endtime - s_paintedtime);
		for (i=0 ; i<count ; i++)
			paintbuffer[i].left = paintbuffer[i].right = sin((s_paintedtime+i)*0.1)*20000*256;
	}


	if (dma.samplebits == 16 && dma.channels == 2)
	{	// optimized case
		S_TransferStereo16 (pbuf, endtime);
	}
	else
	{	// general case
		p = (int *) paintbuffer;
		count = (endtime - s_paintedtime) * dma.channels;
		out_mask = dma.samples - 1; 
		out_idx = s_paintedtime * dma.channels & out_mask;
		step = 3 - dma.channels;

		if (dma.samplebits == 16)
		{
			short *out = (short *) pbuf;
			while (count--)
			{
				val = *p >> 8;
				p+= step;
				if (val > 0x7fff)
					val = 0x7fff;
				else if (val < -32768)
					val = -32768;
				out[out_idx] = val;
				out_idx = (out_idx + 1) & out_mask;
			}
		}
		else if (dma.samplebits == 8)
		{
			unsigned char *out = (unsigned char *) pbuf;
			while (count--)
			{
				val = *p >> 8;
				p+= step;
				if (val > 0x7fff)
					val = 0x7fff;
				else if (val < -32768)
					val = -32768;
				out[out_idx] = (val>>8) + 128;
				out_idx = (out_idx + 1) & out_mask;
			}
		}
	}
}


/*
===============================================================================

CHANNEL MIXING

===============================================================================
*/

static void S_PaintChannelFrom16( channel_t *ch, const sfx_t *sc, int count, int sampleOffset, int bufferOffset ) {
	int						data, aoff, boff;
	int						leftvol, rightvol;
	int						i, j;
	portable_samplepair_t	*samp;
	sndBuffer				*chunk;
	short					*samples;
	float					ooff, fdata, fdiv, fleftvol, frightvol;

	samp = &paintbuffer[ bufferOffset ];

	if (ch->doppler) {
		sampleOffset = sampleOffset*ch->oldDopplerScale;
	}

	chunk = sc->soundData;
	while (sampleOffset>=SND_CHUNK_SIZE) {
		chunk = chunk->next;
		sampleOffset -= SND_CHUNK_SIZE;
		if (!chunk) {
			chunk = sc->soundData;
		}
	}

	if (!ch->doppler || ch->dopplerScale==1.0f) {
#if idppc_altivec
		vector signed short volume_vec;
		vector unsigned int volume_shift;
		int vectorCount, samplesLeft, chunkSamplesLeft;
#endif
		leftvol = ch->leftvol*snd_vol;
		rightvol = ch->rightvol*snd_vol;
		samples = chunk->sndChunk;
#if idppc_altivec
		((short *)&volume_vec)[0] = leftvol;
		((short *)&volume_vec)[1] = leftvol;
		((short *)&volume_vec)[4] = leftvol;
		((short *)&volume_vec)[5] = leftvol;
		((short *)&volume_vec)[2] = rightvol;
		((short *)&volume_vec)[3] = rightvol;
		((short *)&volume_vec)[6] = rightvol;
		((short *)&volume_vec)[7] = rightvol;
		volume_shift = vec_splat_u32(8);
		i = 0;

		while(i < count) {
			/* Try to align destination to 16-byte boundary */
			while(i < count && (((unsigned long)&samp[i] & 0x1f) || ((count-i) < 8) || ((SND_CHUNK_SIZE - sampleOffset) < 8))) {
				data  = samples[sampleOffset++];
				samp[i].left += (data * leftvol)>>8;
				samp[i].right += (data * rightvol)>>8;
	
				if (sampleOffset == SND_CHUNK_SIZE) {
					chunk = chunk->next;
					samples = chunk->sndChunk;
					sampleOffset = 0;
				}
				i++;
			}
			/* Destination is now aligned.  Process as many 8-sample 
			   chunks as we can before we run out of room from the current
			   sound chunk.  We do 8 per loop to avoid extra source data reads. */
			samplesLeft = count - i;
			chunkSamplesLeft = SND_CHUNK_SIZE - sampleOffset;
			if(samplesLeft > chunkSamplesLeft)
				samplesLeft = chunkSamplesLeft;
			
			vectorCount = samplesLeft / 8;
			
			if(vectorCount)
			{
				vector unsigned char tmp;
				vector short s0, s1, sampleData0, sampleData1;
				vector short samples0, samples1;
				vector signed int left0, right0;
				vector signed int merge0, merge1;
				vector signed int d0, d1, d2, d3;				
				vector unsigned char samplePermute0 = 
					(vector unsigned char)(0, 1, 4, 5, 0, 1, 4, 5, 2, 3, 6, 7, 2, 3, 6, 7);
				vector unsigned char samplePermute1 = 
					(vector unsigned char)(8, 9, 12, 13, 8, 9, 12, 13, 10, 11, 14, 15, 10, 11, 14, 15);
				vector unsigned char loadPermute0, loadPermute1;
				
				// Rather than permute the vectors after we load them to do the sample
				// replication and rearrangement, we permute the alignment vector so
				// we do everything in one step below and avoid data shuffling.
				tmp = vec_lvsl(0,&samples[sampleOffset]);								
				loadPermute0 = vec_perm(tmp,tmp,samplePermute0);
				loadPermute1 = vec_perm(tmp,tmp,samplePermute1);
				
				s0 = *(vector short *)&samples[sampleOffset];
				while(vectorCount)
				{
					/* Load up source (16-bit) sample data */
					s1 = *(vector short *)&samples[sampleOffset+7];
					
					/* Load up destination sample data */
					d0 = *(vector signed int *)&samp[i];
					d1 = *(vector signed int *)&samp[i+2];
					d2 = *(vector signed int *)&samp[i+4];
					d3 = *(vector signed int *)&samp[i+6];

					sampleData0 = vec_perm(s0,s1,loadPermute0);
					sampleData1 = vec_perm(s0,s1,loadPermute1);
					
					merge0 = vec_mule(sampleData0,volume_vec);
					merge0 = vec_sra(merge0,volume_shift);	/* Shift down to proper range */
					
					merge1 = vec_mulo(sampleData0,volume_vec);
					merge1 = vec_sra(merge1,volume_shift);
					
					d0 = vec_add(merge0,d0);
					d1 = vec_add(merge1,d1);
					
					merge0 = vec_mule(sampleData1,volume_vec);
					merge0 = vec_sra(merge0,volume_shift);	/* Shift down to proper range */
					
					merge1 = vec_mulo(sampleData1,volume_vec);
					merge1 = vec_sra(merge1,volume_shift);					

					d2 = vec_add(merge0,d2);
					d3 = vec_add(merge1,d3);

					/* Store destination sample data */
					*(vector signed int *)&samp[i] = d0;
					*(vector signed int *)&samp[i+2] = d1;
					*(vector signed int *)&samp[i+4] = d2;
					*(vector signed int *)&samp[i+6] = d3;

					i += 8;
					vectorCount--;
					s0 = s1;
					sampleOffset += 8;
				}
				if (sampleOffset == SND_CHUNK_SIZE) {
					chunk = chunk->next;
					samples = chunk->sndChunk;
					sampleOffset = 0;
				}
			}
		}
#else			
		for ( i=0 ; i<count ; i++ ) {
			data  = samples[sampleOffset++];
			samp[i].left += (data * leftvol)>>8;
			samp[i].right += (data * rightvol)>>8;

			if (sampleOffset == SND_CHUNK_SIZE) {
				chunk = chunk->next;
				samples = chunk->sndChunk;
				sampleOffset = 0;
			}
		}
#endif
	} else {
		fleftvol = ch->leftvol*snd_vol;
		frightvol = ch->rightvol*snd_vol;

		ooff = sampleOffset;
		samples = chunk->sndChunk;
		



		for ( i=0 ; i<count ; i++ ) {

			aoff = ooff;
			ooff = ooff + ch->dopplerScale;
			boff = ooff;
			fdata = 0;
			for (j=aoff; j<boff; j++) {
				if (j == SND_CHUNK_SIZE) {
					chunk = chunk->next;
					if (!chunk) {
						chunk = sc->soundData;
					}
					samples = chunk->sndChunk;
					ooff -= SND_CHUNK_SIZE;
				}
				fdata  += samples[j&(SND_CHUNK_SIZE-1)];
			}
			fdiv = 256 * (boff-aoff);
			samp[i].left += (fdata * fleftvol)/fdiv;
			samp[i].right += (fdata * frightvol)/fdiv;
		}
	}
}

void S_PaintChannelFromWavelet( channel_t *ch, sfx_t *sc, int count, int sampleOffset, int bufferOffset ) {
	int						data;
	int						leftvol, rightvol;
	int						i;
	portable_samplepair_t	*samp;
	sndBuffer				*chunk;
	short					*samples;

	leftvol = ch->leftvol*snd_vol;
	rightvol = ch->rightvol*snd_vol;

	i = 0;
	samp = &paintbuffer[ bufferOffset ];
	chunk = sc->soundData;
	while (sampleOffset>=(SND_CHUNK_SIZE_FLOAT*4)) {
		chunk = chunk->next;
		sampleOffset -= (SND_CHUNK_SIZE_FLOAT*4);
		i++;
	}

	if (i!=sfxScratchIndex || sfxScratchPointer != sc) {
		S_AdpcmGetSamples( chunk, sfxScratchBuffer );
		sfxScratchIndex = i;
		sfxScratchPointer = sc;
	}

	samples = sfxScratchBuffer;

	for ( i=0 ; i<count ; i++ ) {
		data  = samples[sampleOffset++];
		samp[i].left += (data * leftvol)>>8;
		samp[i].right += (data * rightvol)>>8;

		if (sampleOffset == SND_CHUNK_SIZE*2) {
			chunk = chunk->next;
			decodeWavelet(chunk, sfxScratchBuffer);
			sfxScratchIndex++;
			sampleOffset = 0;
		}
	}
}

void S_PaintChannelFromADPCM( channel_t *ch, sfx_t *sc, int count, int sampleOffset, int bufferOffset ) {
	int						data;
	int						leftvol, rightvol;
	int						i;
	portable_samplepair_t	*samp;
	sndBuffer				*chunk;
	short					*samples;

	leftvol = ch->leftvol*snd_vol;
	rightvol = ch->rightvol*snd_vol;

	i = 0;
	samp = &paintbuffer[ bufferOffset ];
	chunk = sc->soundData;

	if (ch->doppler) {
		sampleOffset = sampleOffset*ch->oldDopplerScale;
	}

	while (sampleOffset>=(SND_CHUNK_SIZE*4)) {
		chunk = chunk->next;
		sampleOffset -= (SND_CHUNK_SIZE*4);
		i++;
	}

	if (i!=sfxScratchIndex || sfxScratchPointer != sc) {
		S_AdpcmGetSamples( chunk, sfxScratchBuffer );
		sfxScratchIndex = i;
		sfxScratchPointer = sc;
	}

	samples = sfxScratchBuffer;

	for ( i=0 ; i<count ; i++ ) {
		data  = samples[sampleOffset++];
		samp[i].left += (data * leftvol)>>8;
		samp[i].right += (data * rightvol)>>8;

		if (sampleOffset == SND_CHUNK_SIZE*4) {
			chunk = chunk->next;
			S_AdpcmGetSamples( chunk, sfxScratchBuffer);
			sampleOffset = 0;
			sfxScratchIndex++;
		}
	}
}

void S_PaintChannelFromMuLaw( channel_t *ch, sfx_t *sc, int count, int sampleOffset, int bufferOffset ) {
	int						data;
	int						leftvol, rightvol;
	int						i;
	portable_samplepair_t	*samp;
	sndBuffer				*chunk;
	byte					*samples;
	float					ooff;

	leftvol = ch->leftvol*snd_vol;
	rightvol = ch->rightvol*snd_vol;

	samp = &paintbuffer[ bufferOffset ];
	chunk = sc->soundData;
	while (sampleOffset>=(SND_CHUNK_SIZE*2)) {
		chunk = chunk->next;
		sampleOffset -= (SND_CHUNK_SIZE*2);
		if (!chunk) {
			chunk = sc->soundData;
		}
	}

	if (!ch->doppler) {
		samples = (byte *)chunk->sndChunk + sampleOffset;
		for ( i=0 ; i<count ; i++ ) {
			data  = mulawToShort[*samples];
			samp[i].left += (data * leftvol)>>8;
			samp[i].right += (data * rightvol)>>8;
			samples++;
			if (samples == (byte *)chunk->sndChunk+(SND_CHUNK_SIZE*2)) {
				chunk = chunk->next;
				samples = (byte *)chunk->sndChunk;
			}
		}
	} else {
		ooff = sampleOffset;
		samples = (byte *)chunk->sndChunk;
		for ( i=0 ; i<count ; i++ ) {
			data  = mulawToShort[samples[(int)(ooff)]];
			ooff = ooff + ch->dopplerScale;
			samp[i].left += (data * leftvol)>>8;
			samp[i].right += (data * rightvol)>>8;
			if (ooff >= SND_CHUNK_SIZE*2) {
				chunk = chunk->next;
				if (!chunk) {
					chunk = sc->soundData;
				}
				samples = (byte *)chunk->sndChunk;
				ooff = 0.0;
			}
		}
	}
}

/*
===================
S_PaintChannels
===================
*/
/*
===================
S_ToneControl

WALKER: тембр (s_bass, s_treble: -12..+12 дБ, меню SOUND) и ограничитель уровня на всю смесь
перед выводом.

29.11.2026: два полочных фильтра второго порядка (формулы RBJ Audio EQ Cookbook, крутизна
S = 1): низкие - полка ниже 250 Гц, высокие - выше 3500 Гц.

30.11.2026, хрипы на шагах при убавленных низких. Причина в коде: S_GetSoundtime каждый кадр
ставит s_paintedtime = s_soundtime + s_mixPreStep * dma.speed, то есть кусок впереди
воспроизведения смешивается заново много раз. Фильтр же хранил состояние так, будто каждый
отсчёт проходит через него один раз: при повторном смешивании в начало куска попадало
состояние от его конца (на 0,05..0,2 с позже) - на каждом кадре ступенька в сигнале. Шаги
почти целиком из низких частот, и на них ступеньки громче всего. Теперь состояние фильтров и
ограничителя записывается по времени отсчёта в кольцевую историю (TONE_HISTORY пар), и
повторное смешивание с момента t начинается с состояния, которое было перед t.

Подъём полки (+дБ) больше не поднимает уровень: фильтр с подъёмом G умножается на -G дБ,
то есть +низкие = те же низкие и убавленные высокие. Иначе +12 дБ низких поднимали пики
шагов в 3,7 раза, и смесь упиралась в предел 16 бит.

Ограничитель: огибающая пиков (мгновенная атака, удержание TONE_HOLD, спад TONE_RELEASE) и
усиление TONE_THRESHOLD / огибающая, если огибающая выше порога. Сколько бы звуков ни
сложилось и где бы ни стояли ползунки громкости, на выходе не больше порога, и предел 16 бит
(жёсткое срезание - хрип) не достигается.
===================
*/
// TONE-CORE-BEGIN (walker/tools/sound_tone_test.c собирает этот кусок отдельно для проверки)
#define TONE_BASS_HZ	250.0f
#define TONE_TREBLE_HZ	3500.0f
#define TONE_LIMIT_DB	12.0f
#define TONE_HISTORY	65536					// пар отсчётов, степень двойки (> s_mixahead)
#define TONE_FULL_SCALE	( 32767.0f * 256.0f )	// paintbuffer: отсчёт 16 бит << 8
#define TONE_THRESHOLD	( 0.89f * TONE_FULL_SCALE )
#define TONE_HOLD		0.005f					// с
#define TONE_RELEASE	0.15f					// с, спад огибающей в e раз

typedef struct {
	float	b0, b1, b2, a1, a2;
} toneCoefficients_t;

typedef struct {
	float	input[2];		// смесь до фильтров (левый, правый)
	float	bass[2];		// после полки низких
	float	treble[2];		// после полки высоких
	float	envelope;		// огибающая ограничителя
	int		hold;			// сколько отсчётов ещё держать огибающую
} toneHistory_t;

static toneHistory_t		toneHistory[TONE_HISTORY];
static int					toneProcessedEnd = -1;		// после какого отсчёта история не записана
static toneCoefficients_t	toneBass, toneTreble;
static float				toneBassDb = -100, toneTrebleDb = -100;
static int					toneSpeed = 0;
static float				toneReleaseFactor = 1;
static int					toneHoldSamples = 0;

static float S_ToneClamp( float gain ) {
	if ( gain > TONE_LIMIT_DB ) {
		return TONE_LIMIT_DB;
	}
	if ( gain < -TONE_LIMIT_DB ) {
		return -TONE_LIMIT_DB;
	}
	return gain;
}

static void S_ToneShelf( toneCoefficients_t *filter, float frequency, float gain, qboolean high, int speed ) {
	float	amplitude = pow( 10.0f, gain / 40.0f );
	float	omega = 2.0f * M_PI * frequency / speed;
	float	cosine = cos( omega );
	float	alpha = sin( omega ) / 2.0f * sqrt( 2.0f );		// S = 1
	float	root = 2.0f * sqrt( amplitude ) * alpha;
	float	plus = amplitude + 1, minus = amplitude - 1;
	float	a0, makeup;

	if ( high ) {
		filter->b0 = amplitude * ( plus + minus * cosine + root );
		filter->b1 = -2 * amplitude * ( minus + plus * cosine );
		filter->b2 = amplitude * ( plus + minus * cosine - root );
		a0 = plus - minus * cosine + root;
		filter->a1 = 2 * ( minus - plus * cosine );
		filter->a2 = plus - minus * cosine - root;
	} else {
		filter->b0 = amplitude * ( plus - minus * cosine + root );
		filter->b1 = 2 * amplitude * ( minus - plus * cosine );
		filter->b2 = amplitude * ( plus - minus * cosine - root );
		a0 = plus + minus * cosine + root;
		filter->a1 = -2 * ( minus + plus * cosine );
		filter->a2 = plus + minus * cosine - root;
	}
	// подъём не громче 0 дБ: полка +G умножается на -G дБ
	makeup = gain > 0 ? pow( 10.0f, -gain / 20.0f ) : 1.0f;
	filter->b0 *= makeup / a0; filter->b1 *= makeup / a0; filter->b2 *= makeup / a0;
	filter->a1 /= a0; filter->a2 /= a0;
}

static float S_ToneBiquad( const toneCoefficients_t *filter, float input, float input1, float input2, float output1, float output2 ) {
	float	output = filter->b0 * input + filter->b1 * input1 + filter->b2 * input2 - filter->a1 * output1 - filter->a2 * output2;

	if ( output > -1e-3f && output < 1e-3f ) {
		output = 0;			// без денормализованных чисел в тишине (медленно на старых процессорах)
	}
	return output;
}

static int S_ToneSample( float value ) {
	if ( value > 2147483000.0f ) {
		return 2147483000;
	}
	if ( value < -2147483000.0f ) {
		return -2147483000;
	}
	return (int)value;
}

/*
S_ToneProcess: count пар отсчётов buffer, первая - отсчёт startTime (s_paintedtime). Отсчёты,
уже прошедшие раньше, считаются заново от состояния истории перед startTime.
*/
static void S_ToneProcess( portable_samplepair_t *buffer, int startTime, int count, float bassDb, float trebleDb, int speed ) {
	toneHistory_t	empty, *previous, *before;
	int				i, channel;

	if ( count <= 0 || speed <= 0 ) {
		return;
	}
	if ( bassDb != toneBassDb || trebleDb != toneTrebleDb || speed != toneSpeed ) {
		S_ToneShelf( &toneBass, TONE_BASS_HZ, bassDb, qfalse, speed );
		S_ToneShelf( &toneTreble, TONE_TREBLE_HZ, trebleDb, qtrue, speed );
		toneBassDb = bassDb;
		toneTrebleDb = trebleDb;
		toneReleaseFactor = exp( -1.0 / ( TONE_RELEASE * speed ) );
		toneHoldSamples = (int)( TONE_HOLD * speed );
		if ( speed != toneSpeed ) {
			toneProcessedEnd = -1;			// другая частота - история не годится
		}
		toneSpeed = speed;
	}
	// история годится, если startTime не дальше записанного и не старше кольца
	memset( &empty, 0, sizeof( empty ) );
	if ( toneProcessedEnd < 0 || startTime > toneProcessedEnd + 1 || startTime < toneProcessedEnd - TONE_HISTORY + 4 ) {
		// пропуск или начало: продолжаем с последнего записанного состояния (или с тишины)
		if ( toneProcessedEnd >= 0 && startTime > toneProcessedEnd ) {
			toneHistory[( startTime - 1 ) & ( TONE_HISTORY - 1 )] = toneHistory[toneProcessedEnd & ( TONE_HISTORY - 1 )];
			toneHistory[( startTime - 2 ) & ( TONE_HISTORY - 1 )] = toneHistory[toneProcessedEnd & ( TONE_HISTORY - 1 )];
		} else {
			toneHistory[( startTime - 1 ) & ( TONE_HISTORY - 1 )] = empty;
			toneHistory[( startTime - 2 ) & ( TONE_HISTORY - 1 )] = empty;
		}
	}
	for ( i = 0; i < count; i++ ) {
		int				time = startTime + i;
		toneHistory_t	*current = &toneHistory[time & ( TONE_HISTORY - 1 )];
		float			peak, gain, sample[2];

		previous = &toneHistory[( time - 1 ) & ( TONE_HISTORY - 1 )];
		before = &toneHistory[( time - 2 ) & ( TONE_HISTORY - 1 )];
		current->input[0] = buffer[i].left;
		current->input[1] = buffer[i].right;
		for ( channel = 0; channel < 2; channel++ ) {
			current->bass[channel] = S_ToneBiquad( &toneBass, current->input[channel],
				previous->input[channel], before->input[channel], previous->bass[channel], before->bass[channel] );
			current->treble[channel] = S_ToneBiquad( &toneTreble, current->bass[channel],
				previous->bass[channel], before->bass[channel], previous->treble[channel], before->treble[channel] );
			sample[channel] = current->treble[channel];
		}
		// ограничитель
		peak = fabs( sample[0] ) > fabs( sample[1] ) ? fabs( sample[0] ) : fabs( sample[1] );
		if ( peak >= previous->envelope ) {
			current->envelope = peak;
			current->hold = toneHoldSamples;
		} else if ( previous->hold > 0 ) {
			current->envelope = previous->envelope;
			current->hold = previous->hold - 1;
		} else {
			current->envelope = previous->envelope * toneReleaseFactor;
			current->hold = 0;
			if ( current->envelope < peak ) {
				current->envelope = peak;
			}
		}
		gain = current->envelope > TONE_THRESHOLD ? TONE_THRESHOLD / current->envelope : 1.0f;
		buffer[i].left = S_ToneSample( sample[0] * gain );
		buffer[i].right = S_ToneSample( sample[1] * gain );
	}
	toneProcessedEnd = startTime + count - 1;
}
// TONE-CORE-END

void S_ToneControl( int count ) {
	if ( !s_bass || !s_treble ) {
		return;
	}
	S_ToneProcess( paintbuffer, s_paintedtime, count, S_ToneClamp( s_bass->value ), S_ToneClamp( s_treble->value ), dma.speed );
}

void S_PaintChannels( int endtime ) {
	int 	i;
	int 	end;
	channel_t *ch;
	sfx_t	*sc;
	int		ltime, count;
	int		sampleOffset;


	snd_vol = s_volume->value*255;

//Com_Printf ("%i to %i\n", s_paintedtime, endtime);
	while ( s_paintedtime < endtime ) {
		// if paintbuffer is smaller than DMA buffer
		// we may need to fill it multiple times
		end = endtime;
		if ( endtime - s_paintedtime > PAINTBUFFER_SIZE ) {
			end = s_paintedtime + PAINTBUFFER_SIZE;
		}

		// clear the paint buffer to either music or zeros
		if ( s_rawend < s_paintedtime ) {
			if ( s_rawend ) {
				//Com_DPrintf ("background sound underrun\n");
			}
			Com_Memset(paintbuffer, 0, (end - s_paintedtime) * sizeof(portable_samplepair_t));
		} else {
			// copy from the streaming sound source
			int		s;
			int		stop;

			stop = (end < s_rawend) ? end : s_rawend;

			for ( i = s_paintedtime ; i < stop ; i++ ) {
				s = i&(MAX_RAW_SAMPLES-1);
				paintbuffer[i-s_paintedtime] = s_rawsamples[s];
			}
//		if (i != end)
//			Com_Printf ("partial stream\n");
//		else
//			Com_Printf ("full stream\n");
			for ( ; i < end ; i++ ) {
				paintbuffer[i-s_paintedtime].left =
				paintbuffer[i-s_paintedtime].right = 0;
			}
		}

		// paint in the channels.
		ch = s_channels;
		for ( i = 0; i < MAX_CHANNELS ; i++, ch++ ) {		
			if ( !ch->thesfx || (ch->leftvol<0.25 && ch->rightvol<0.25 )) {
				continue;
			}

			ltime = s_paintedtime;
			sc = ch->thesfx;

			sampleOffset = ltime - ch->startSample;
			count = end - ltime;
			if ( sampleOffset + count > sc->soundLength ) {
				count = sc->soundLength - sampleOffset;
			}

			if ( count > 0 ) {	
				if( sc->soundCompressionMethod == 1) {
					S_PaintChannelFromADPCM		(ch, sc, count, sampleOffset, ltime - s_paintedtime);
				} else if( sc->soundCompressionMethod == 2) {
					S_PaintChannelFromWavelet	(ch, sc, count, sampleOffset, ltime - s_paintedtime);
				} else if( sc->soundCompressionMethod == 3) {
					S_PaintChannelFromMuLaw	(ch, sc, count, sampleOffset, ltime - s_paintedtime);
				} else {
					S_PaintChannelFrom16		(ch, sc, count, sampleOffset, ltime - s_paintedtime);
				}
			}
		}

		// paint in the looped channels.
		ch = loop_channels;
		for ( i = 0; i < numLoopChannels ; i++, ch++ ) {		
			if ( !ch->thesfx || (!ch->leftvol && !ch->rightvol )) {
				continue;
			}

			ltime = s_paintedtime;
			sc = ch->thesfx;

			if (sc->soundData==NULL || sc->soundLength==0) {
				continue;
			}
			// we might have to make two passes if it
			// is a looping sound effect and the end of
			// the sample is hit
			do {
				sampleOffset = (ltime % sc->soundLength);

				count = end - ltime;
				if ( sampleOffset + count > sc->soundLength ) {
					count = sc->soundLength - sampleOffset;
				}

				if ( count > 0 ) {	
					if( sc->soundCompressionMethod == 1) {
						S_PaintChannelFromADPCM		(ch, sc, count, sampleOffset, ltime - s_paintedtime);
					} else if( sc->soundCompressionMethod == 2) {
						S_PaintChannelFromWavelet	(ch, sc, count, sampleOffset, ltime - s_paintedtime);
					} else if( sc->soundCompressionMethod == 3) {
						S_PaintChannelFromMuLaw		(ch, sc, count, sampleOffset, ltime - s_paintedtime);
					} else {
						S_PaintChannelFrom16		(ch, sc, count, sampleOffset, ltime - s_paintedtime);
					}
					ltime += count;
				}
			} while ( ltime < end);
		}

		// WALKER: тембр (низкие и высокие частоты) поверх всей смеси
		S_ToneControl( end - s_paintedtime );

		// transfer out according to DMA format
		S_TransferPaintBuffer( end );
		s_paintedtime = end;
	}
}
