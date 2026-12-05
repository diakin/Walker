/*
===========================================================================
WALKER: beacon capture, client side (see game/g_beacons.c).

Each beacon is drawn as a beam of light going up from its middle and a ring on
the ground. The colour depends on who looks: a beacon of the viewer's team is
blue, of the other team red, a free one white; while it is being taken the
colour goes over smoothly. The HUD shows the beacons as letters at the top of
the screen, the points of both teams with the time left, and a bar of the
capture when the player stands on a beacon.

This file is part of WALKER, based on the Quake III Arena source code
(GPL v2, see COPYING.txt).
===========================================================================
*/
#include "cg_local.h"

#define BEAM_HEIGHT			2400
#define BEAM_GLOW_WIDTH		56
#define BEAM_CORE_WIDTH		14

static const vec3_t	colorAlly = { 0.25f, 0.55f, 1.0f };
static const vec3_t	colorEnemy = { 1.0f, 0.22f, 0.16f };
// WALKER (01.12.2026): robot icons in the HUD are drawn over the sky; the light team blue
// was lost on it. A deep saturated blue and a dark shadow under every icon.
static const vec3_t	colorAllyIcon = { 0.05f, 0.24f, 1.0f };
static const vec3_t	colorShadow = { 0.0f, 0.0f, 0.0f };
static const vec3_t	colorFree = { 1.0f, 1.0f, 1.0f };
static const vec3_t	beamAlly = { 0.0f, 0.22f, 1.0f };	// 29.11.2026: the blue beam deeper than the HUD blue (additive, over the sky it went white)

/*
=================
CG_BeaconRelative

Control of the beacon from the viewer's side: +1 own team, -1 the other team.
A spectator sees blue as +1.
=================
*/
static float CG_BeaconRelative( const entityState_t *state ) {
	float	control = state->angles2[0];

	if ( cg.snap && cg.snap->ps.persistant[PERS_TEAM] == TEAM_RED ) {
		return -control;
	}
	return control;
}

static void CG_BeaconColor( float relative, vec3_t color ) {
	float	amount = fabs( relative );
	const float	*team;

	if ( amount > 1 ) {
		amount = 1;
	}
	team = relative > 0 ? colorAlly : colorEnemy;

	color[0] = colorFree[0] + ( team[0] - colorFree[0] ) * amount;
	color[1] = colorFree[1] + ( team[1] - colorFree[1] ) * amount;
	color[2] = colorFree[2] + ( team[2] - colorFree[2] ) * amount;
}

// the colour of the beam: as CG_BeaconColor, the own team in a deeper blue
static void CG_BeaconBeamColor( float relative, vec3_t color ) {
	float	amount = fabs( relative );
	const float	*team = relative > 0 ? beamAlly : colorEnemy;

	if ( amount > 1 ) {
		amount = 1;
	}
	color[0] = colorFree[0] + ( team[0] - colorFree[0] ) * amount;
	color[1] = colorFree[1] + ( team[1] - colorFree[1] ) * amount;
	color[2] = colorFree[2] + ( team[2] - colorFree[2] ) * amount;
}

/*
=================
CG_BeamQuad

A vertical quad turned to the camera.
=================
*/
static void CG_BeamQuad( const vec3_t base, float width, const vec3_t color, float strength ) {
	polyVert_t	verts[4];
	vec3_t		toEye, right, up = { 0, 0, 1 };
	byte		red, green, blue;
	int			index;

	VectorSubtract( cg.refdef.vieworg, base, toEye );
	toEye[2] = 0;
	if ( VectorNormalize( toEye ) < 0.001f ) {
		toEye[0] = 1;
	}
	CrossProduct( up, toEye, right );
	VectorScale( right, width * 0.5f, right );

	red = (byte)( Com_Clamp( 0, 1, color[0] * strength ) * 255 );
	green = (byte)( Com_Clamp( 0, 1, color[1] * strength ) * 255 );
	blue = (byte)( Com_Clamp( 0, 1, color[2] * strength ) * 255 );

	VectorSubtract( base, right, verts[0].xyz );
	VectorAdd( base, right, verts[1].xyz );
	VectorAdd( base, right, verts[2].xyz );
	verts[2].xyz[2] += BEAM_HEIGHT;
	VectorSubtract( base, right, verts[3].xyz );
	verts[3].xyz[2] += BEAM_HEIGHT;
	verts[0].st[0] = 0; verts[0].st[1] = 1;
	verts[1].st[0] = 1; verts[1].st[1] = 1;
	verts[2].st[0] = 1; verts[2].st[1] = 0;
	verts[3].st[0] = 0; verts[3].st[1] = 0;
	for ( index = 0 ; index < 4 ; index++ ) {
		verts[index].modulate[0] = red;
		verts[index].modulate[1] = green;
		verts[index].modulate[2] = blue;
		verts[index].modulate[3] = 255;
	}
	trap_R_AddPolyToScene( cgs.media.beaconBeamShader, 4, verts );
}

/*
=================
Beacon rings

The ring on the ground follows the relief: CM_MarkFragments clips it against the
brushes under the beacon. On wk_islands the ground is made of small triangular
brushes, one ring gave up to 256 fragments, and five rings every frame used up the
renderer limit of polygons (r_maxpolys): the beams of the last beacons were
dropped. The ground does not change, so the fragments are computed once per
beacon and only coloured each frame; the rings are drawn after all beams
(CG_AddBeaconRings, after the packet entities).
=================
*/
#define MAX_RING_BEACONS	8
#define MAX_RING_FRAGMENTS	256
#define MAX_RING_POINTS		1536

typedef struct {
	int			entityNum;			// -1 free
	vec3_t		origin;
	float		radius;
	int			numFragments;
	int			fragmentFirst[MAX_RING_FRAGMENTS];
	int			fragmentPoints[MAX_RING_FRAGMENTS];
	int			numPoints;
	vec3_t		points[MAX_RING_POINTS];
	float		texture[MAX_RING_POINTS][2];
} beaconRing_t;

static beaconRing_t	beaconRings[MAX_RING_BEACONS];
static qboolean		beaconRingsCleared;
static centity_t	*beaconsThisFrame[MAX_RING_BEACONS];
static int			numBeaconsThisFrame;

static beaconRing_t *CG_BeaconRing( const centity_t *cent ) {
	static markFragment_t	fragments[MAX_RING_FRAGMENTS];	// static: too large for the QVM stack
	static vec3_t			markPoints[MAX_RING_POINTS];
	beaconRing_t	*ring, *freeRing = NULL;
	vec3_t			axis[3], corners[4], projection, delta;
	float			radius = cent->currentState.origin2[0];
	int				index, corner, point;

	if ( !beaconRingsCleared ) {
		for ( index = 0 ; index < MAX_RING_BEACONS ; index++ ) {
			beaconRings[index].entityNum = -1;
		}
		beaconRingsCleared = qtrue;
	}
	for ( index = 0 ; index < MAX_RING_BEACONS ; index++ ) {
		ring = &beaconRings[index];
		if ( ring->entityNum == cent->currentState.number ) {
			if ( VectorCompare( ring->origin, cent->lerpOrigin ) && ring->radius == radius ) {
				return ring;
			}
			freeRing = ring;		// moved or resized (a new map): compute again
			break;
		}
		if ( ring->entityNum < 0 && !freeRing ) {
			freeRing = ring;
		}
	}
	if ( !freeRing || radius <= 0 ) {
		return NULL;
	}
	ring = freeRing;
	ring->entityNum = cent->currentState.number;
	VectorCopy( cent->lerpOrigin, ring->origin );
	ring->radius = radius;

	// the same square as CG_ImpactMark with the normal straight up
	VectorSet( axis[0], 0, 0, 1 );
	VectorSet( axis[1], 0, 1, 0 );
	VectorSet( axis[2], -1, 0, 0 );
	for ( index = 0 ; index < 3 ; index++ ) {
		corners[0][index] = ring->origin[index] - radius * axis[1][index] - radius * axis[2][index];
		corners[1][index] = ring->origin[index] + radius * axis[1][index] - radius * axis[2][index];
		corners[2][index] = ring->origin[index] + radius * axis[1][index] + radius * axis[2][index];
		corners[3][index] = ring->origin[index] - radius * axis[1][index] + radius * axis[2][index];
	}
	VectorSet( projection, 0, 0, -20 );
	ring->numFragments = trap_CM_MarkFragments( 4, (void *)corners, projection, MAX_RING_POINTS, markPoints[0],
		MAX_RING_FRAGMENTS, fragments );
	ring->numPoints = 0;
	for ( index = 0 ; index < ring->numFragments ; index++ ) {
		int		count = fragments[index].numPoints;

		if ( count > MAX_VERTS_ON_POLY ) {
			count = MAX_VERTS_ON_POLY;
		}
		ring->fragmentFirst[index] = ring->numPoints;
		ring->fragmentPoints[index] = count;
		for ( corner = 0 ; corner < count ; corner++ ) {
			point = ring->numPoints++;
			VectorCopy( markPoints[fragments[index].firstPoint + corner], ring->points[point] );
			VectorSubtract( ring->points[point], ring->origin, delta );
			ring->texture[point][0] = 0.5f + DotProduct( delta, axis[1] ) * 0.5f / radius;
			ring->texture[point][1] = 0.5f + DotProduct( delta, axis[2] ) * 0.5f / radius;
		}
	}
	return ring;
}

static void CG_DrawBeaconRing( centity_t *cent, const vec3_t color ) {
	beaconRing_t	*ring = CG_BeaconRing( cent );
	polyVert_t		verts[MAX_VERTS_ON_POLY];
	byte			red, green, blue;
	int				fragment, corner, point;

	if ( !ring ) {
		return;
	}
	red = (byte)( Com_Clamp( 0, 1, color[0] ) * 255 );
	green = (byte)( Com_Clamp( 0, 1, color[1] ) * 255 );
	blue = (byte)( Com_Clamp( 0, 1, color[2] ) * 255 );
	for ( fragment = 0 ; fragment < ring->numFragments ; fragment++ ) {
		for ( corner = 0 ; corner < ring->fragmentPoints[fragment] ; corner++ ) {
			point = ring->fragmentFirst[fragment] + corner;
			VectorCopy( ring->points[point], verts[corner].xyz );
			verts[corner].st[0] = ring->texture[point][0];
			verts[corner].st[1] = ring->texture[point][1];
			verts[corner].modulate[0] = red;
			verts[corner].modulate[1] = green;
			verts[corner].modulate[2] = blue;
			verts[corner].modulate[3] = 255;
		}
		trap_R_AddPolyToScene( cgs.media.beaconRingShader, ring->fragmentPoints[fragment], verts );
	}
}

/*
=================
CG_BeaconPulse
=================
*/
static float CG_BeaconPulse( const entityState_t *state ) {
	// a beacon being fought for flickers a little
	return ( state->generic1 == 3 ) ? 0.75f + 0.25f * sin( cg.time * 0.02f ) : 1.0f;
}

/*
=================
CG_Beacon

the beam; the ring follows in CG_AddBeaconRings
=================
*/
void CG_Beacon( centity_t *cent ) {
	const entityState_t	*state = &cent->currentState;
	vec3_t				color;
	float				pulse = CG_BeaconPulse( state );

	CG_BeaconBeamColor( CG_BeaconRelative( state ), color );
	CG_BeamQuad( cent->lerpOrigin, BEAM_GLOW_WIDTH, color, 0.45f * pulse );
	CG_BeamQuad( cent->lerpOrigin, BEAM_CORE_WIDTH, color, 1.0f * pulse );
	if ( numBeaconsThisFrame < MAX_RING_BEACONS ) {
		beaconsThisFrame[numBeaconsThisFrame++] = cent;
	}
}

/*
=================
CG_AddBeaconRings

after CG_AddPacketEntities: rings of the beacons drawn this frame
=================
*/
void CG_AddBeaconRings( void ) {
	int		index;
	vec3_t	color;
	float	pulse;

	for ( index = 0 ; index < numBeaconsThisFrame ; index++ ) {
		centity_t	*cent = beaconsThisFrame[index];

		pulse = CG_BeaconPulse( &cent->currentState );
		CG_BeaconColor( CG_BeaconRelative( &cent->currentState ), color );
		VectorScale( color, pulse, color );
		if ( cg_addMarks.integer ) {
			CG_DrawBeaconRing( cent, color );
		}
	}
	numBeaconsThisFrame = 0;
}

/*
=================
CG_DrawBeaconTop and CG_DrawRobotStatus (WALKER HUD as in War Robots)
=================
*/
#define TOP_DISC		22			// beacon circle
#define TOP_DISC_GAP	5
#define TOP_BAR_WIDTH	90
#define TOP_BAR_HEIGHT	12
#define TOP_ICON		12			// robot icon of a player

// "33286" -> "33 286"
static const char *CG_GroupedNumber( int value ) {
	static char	buffer[32];
	char		digits[16];
	int			length, index, out = 0;

	Com_sprintf( digits, sizeof( digits ), "%i", value < 0 ? -value : value );
	length = strlen( digits );
	if ( value < 0 ) {
		buffer[out++] = '-';
	}
	for ( index = 0 ; index < length ; index++ ) {
		if ( index > 0 && ( length - index ) % 3 == 0 ) {
			buffer[out++] = ' ';
		}
		buffer[out++] = digits[index];
	}
	buffer[out] = 0;
	return buffer;
}

static void CG_DrawTinted( float x, float y, float width, float height, qhandle_t shader, const float *rgb, float alpha ) {
	vec4_t	color;

	VectorCopy( rgb, color );
	color[3] = alpha;
	trap_R_SetColor( color );
	CG_DrawPic( x, y, width, height, shader );
	trap_R_SetColor( NULL );
}

/*
================
CG_DrawRobotIcon

WALKER (01.12.2026): a robot icon with a dark shadow one unit down and right, so that
it reads on the sky as well as on the ground.
================
*/
static void CG_DrawRobotIcon( float x, float y, float size, const float *rgb, float alpha ) {
	CG_DrawTinted( x + 1, y + 1, size, size, cgs.media.hudRobot, colorShadow, 0.75f * alpha );
	CG_DrawTinted( x, y, size, size, cgs.media.hudRobot, rgb, alpha );
}

static float CG_Clamp01( float value ) {
	if ( value < 0 ) {
		return 0;
	}
	if ( value > 1 ) {
		return 1;
	}
	return value;
}

static void CG_DrawBeaconTop( const entityState_t **states, int count ) {
	vec4_t		back = { 0.05f, 0.08f, 0.10f, 0.55f }, white = { 1, 1, 1, 1 };
	vec4_t		fill;
	const char	*label;
	int			allyTeam = cg.snap->ps.persistant[PERS_TEAM] == TEAM_RED ? TEAM_RED : TEAM_BLUE;
	int			enemyTeam = allyTeam == TEAM_RED ? TEAM_BLUE : TEAM_RED;
	int			allyPoints = allyTeam == TEAM_RED ? cgs.scores1 : cgs.scores2;
	int			enemyPoints = allyTeam == TEAM_RED ? cgs.scores2 : cgs.scores1;
	int			maxPoints = atoi( Info_ValueForKey( CG_ConfigString( CS_SERVERINFO ), "g_beaconPoints" ) );
	int			index, client, allies = 0, enemies = 0, seconds;
	float		discsWidth, left, right, x, y, barY, share;

	if ( maxPoints <= 0 ) {
		maxPoints = 1000;
	}

	// time and the players of both teams
	y = 4;
	if ( cgs.timelimit > 0 ) {
		seconds = ( cgs.timelimit * 60000 - ( cg.time - cgs.levelStartTime ) ) / 1000;
		if ( seconds < 0 ) {
			seconds = 0;
		}
		label = va( "%02i:%02i", seconds / 60, seconds % 60 );
		CG_DrawStringExt( 320 - CG_DrawStrlen( label ) * 7, y, label, white, qtrue, qfalse, 14, 18, 0 );
	}
	for ( client = 0 ; client < MAX_CLIENTS ; client++ ) {
		const clientInfo_t	*info = &cgs.clientinfo[client];
		if ( !info->infoValid || ( info->team != allyTeam && info->team != enemyTeam ) ) {
			continue;
		}
		if ( info->team == allyTeam ) {
			x = 320 - 44 - ( ++allies ) * ( TOP_ICON + 3 );
			CG_DrawRobotIcon( x, y + 3, TOP_ICON, colorAllyIcon, 1 );
		} else {
			x = 320 + 44 + ( enemies++ ) * ( TOP_ICON + 3 );
			CG_DrawRobotIcon( x, y + 3, TOP_ICON, colorEnemy, 1 );
		}
	}

	// beacons between the point bars
	y = 26;
	discsWidth = count * TOP_DISC + ( count - 1 ) * TOP_DISC_GAP;
	left = 320 - discsWidth * 0.5f;
	right = 320 + discsWidth * 0.5f;
	for ( index = 0 ; index < count ; index++ ) {
		const entityState_t	*state = states[index];
		vec3_t				color;
		char				name[2];

		x = left + index * ( TOP_DISC + TOP_DISC_GAP );
		// a held beacon in the full team colour, one being taken lighter
		CG_BeaconColor( CG_BeaconRelative( state ), color );
		CG_DrawTinted( x - 1, y - 1, TOP_DISC + 2, TOP_DISC + 2, cgs.media.hudDisc, colorBlack, 0.6f );
		CG_DrawTinted( x, y, TOP_DISC, TOP_DISC, cgs.media.hudDisc, color, 0.92f );
		if ( state->generic1 == 3 && ( cg.time / 250 ) % 2 ) {
			CG_DrawTinted( x - 2, y - 2, TOP_DISC + 4, TOP_DISC + 4, cgs.media.hudRing, colorWhite, 1 );
		}
		name[0] = 'A' + state->modelindex2;
		name[1] = 0;
		CG_DrawStringExt( x + ( TOP_DISC - 12 ) * 0.5f, y + ( TOP_DISC - 14 ) * 0.5f, name, white, qtrue, qfalse, 12, 14, 1 );
	}
	if ( count == 0 ) {
		left = right = 320;
	}

	// the bars: full at the start, empty when the team has no points left
	barY = y + ( TOP_DISC - TOP_BAR_HEIGHT ) * 0.5f;
	share = CG_Clamp01( (float)allyPoints / maxPoints );
	x = left - 8 - TOP_BAR_WIDTH;
	CG_FillRect( x, barY, TOP_BAR_WIDTH, TOP_BAR_HEIGHT, back );
	VectorCopy( colorAlly, fill ); fill[3] = 0.95f;
	CG_FillRect( x + TOP_BAR_WIDTH * ( 1 - share ), barY, TOP_BAR_WIDTH * share, TOP_BAR_HEIGHT, fill );
	label = va( "%i", allyPoints );
	CG_DrawStringExt( x + TOP_BAR_WIDTH - 4 - CG_DrawStrlen( label ) * 7, barY + 1, label, white, qtrue, qfalse, 7, 10, 0 );

	share = CG_Clamp01( (float)enemyPoints / maxPoints );
	x = right + 8;
	CG_FillRect( x, barY, TOP_BAR_WIDTH, TOP_BAR_HEIGHT, back );
	VectorCopy( colorEnemy, fill ); fill[3] = 0.95f;
	CG_FillRect( x, barY, TOP_BAR_WIDTH * share, TOP_BAR_HEIGHT, fill );
	label = va( "%i", enemyPoints );
	CG_DrawStringExt( x + 4, barY + 1, label, white, qtrue, qfalse, 7, 10, 0 );
}

/*
=================
CG_DrawRobotStatus

the own robot in the upper left corner as in War Robots: the pilot's name, the
structure as a number and a green bar, the shield as a thin blue bar under it,
the robots left in the hangar (beacon game) as icons
=================
*/
void CG_DrawRobotStatus( void ) {
	const playerState_t	*ps = &cg.snap->ps;
	vec4_t		back = { 0.05f, 0.08f, 0.10f, 0.6f }, white = { 1, 1, 1, 1 };
	vec4_t		green = { 0.16f, 0.72f, 0.52f, 0.95f }, low = { 0.95f, 0.25f, 0.18f, 0.95f };
	vec4_t		shieldColor = { 0.45f, 0.82f, 1.0f, 0.95f };
	float		x = 6, y = 4, width = 140, share;
	float		*barColor;
	int			health = ps->stats[STAT_HEALTH], maxHealth = ps->stats[STAT_MAX_HEALTH];
	int			index;

	if ( cg_drawStatus.integer == 0 || health <= 0 ) {
		return;
	}
	CG_DrawStringExt( x, y, cgs.clientinfo[ps->clientNum].name, white, qfalse, qfalse, 7, 10, 24 );
	y += 12;
	CG_DrawStringExt( x, y, CG_GroupedNumber( health * ROBOT_HEALTH_SCALE ), white, qtrue, qfalse, 13, 18, 0 );
	y += 20;
	share = maxHealth > 0 ? CG_Clamp01( (float)health / maxHealth ) : 1;
	// a quarter left: the bar turns red and blinks
	if ( share > 0.25f ) {
		barColor = green;
	} else {
		barColor = ( cg.time >> 8 ) & 1 ? low : back;
	}
	CG_FillRect( x, y, width, 10, back );
	CG_FillRect( x, y, width * share, 10, barColor );
	y += 11;
	if ( ps->stats[STAT_MAX_SHIELD] > 0 ) {
		share = CG_Clamp01( (float)ps->stats[STAT_SHIELD] / ps->stats[STAT_MAX_SHIELD] );
		CG_FillRect( x, y, width, 4, back );
		CG_FillRect( x, y, width * share, 4, shieldColor );
		y += 6;
	}
	if ( cgs.gametype == GT_BEACONS ) {
		for ( index = 0 ; index < ps->stats[STAT_ROBOTS] ; index++ ) {
			CG_DrawRobotIcon( x + index * 15, y + 1, 13, index == 0 ? colorWhite : colorAllyIcon, 1.0f );
		}
		y += 17;
	}
	// WALKER 02.12.2026: the ability of the space key (STRIZH: DASH): a box a charge; the
	// charge coming back fills its box, the seconds to it beside
	{
		const playerState_t	*predicted = &cg.predictedPlayerState;
		int		type = predicted->ammo[ABILITY_AMMO_TYPE];
		int		maxCharges = type > ABILITY_NONE && type < ABILITY_COUNT ? bg_abilities[type].charges : 0;
		int		charges = predicted->ammo[ABILITY_AMMO_CHARGES];
		int		reload = predicted->ammo[ABILITY_AMMO_RELOAD];
		vec4_t	dashColor = { 1.0f, 0.6f, 0.15f, 0.95f }, bright = { 1.0f, 0.9f, 0.5f, 1.0f };
		float	boxX = x + 34, boxWidth = 16, gap = 3;

		if ( maxCharges > 0 && maxCharges <= 8 ) {
			float	full = maxCharges * ( boxWidth + gap ) - gap;

			CG_DrawStringExt( x, y, bg_abilities[type].title, white, qfalse, qfalse, 7, 10, 0 );
			for ( index = 0 ; index < maxCharges ; index++ ) {
				float	left = boxX + index * ( boxWidth + gap );
				CG_FillRect( left, y + 1, boxWidth, 8, back );
				if ( index < charges ) {
					CG_FillRect( left, y + 1, boxWidth, 8, predicted->ammo[ABILITY_AMMO_TIME] > 0 ? bright : dashColor );
				} else if ( index == charges && reload > 0 ) {
					share = CG_Clamp01( 1.0f - (float)reload / bg_abilities[type].reload );
					CG_FillRect( left, y + 7, boxWidth * share, 2, dashColor );
				}
			}
			if ( reload > 0 ) {
				CG_DrawStringExt( boxX + full + 6, y, va( "%.1f", reload * 0.001f ), white, qfalse, qfalse, 7, 10, 0 );
			}
		}
	}
}

/*
=================
CG_DrawBeacons

HUD of the beacon game.
=================
*/
void CG_DrawBeacons( void ) {
	int				index, count = 0, letter;
	const entityState_t	*states[8];
	const entityState_t	*standing = NULL;
	float			x, y, relative;
	vec4_t			fill, frame = { 0, 0, 0, 0.8f }, text = { 1, 1, 1, 1 };
	const char		*label;

	if ( cgs.gametype != GT_BEACONS || !cg.snap ) {
		return;
	}
	for ( index = 0 ; index < cg.snap->numEntities && count < 8 ; index++ ) {
		if ( cg.snap->entities[index].eType == ET_BEACON ) {
			states[count++] = &cg.snap->entities[index];
		}
	}
	// beacons in order of their letters
	for ( index = 1 ; index < count ; index++ ) {
		const entityState_t	*moved = states[index];
		int					place = index;
		while ( place > 0 && states[place - 1]->modelindex2 > moved->modelindex2 ) {
			states[place] = states[place - 1];
			place--;
		}
		states[place] = moved;
	}

	// WALKER: the top of the screen as in War Robots: the time in the middle, the players
	// of both teams beside it, under it the beacons as circles between the bars of the
	// team points (own team blue on the left, the other red on the right; a bar shrinks
	// towards its outer end)
	CG_DrawBeaconTop( states, count );

	for ( index = 0 ; index < count ; index++ ) {
		// is the player on this beacon?
		if ( cg.snap->ps.stats[STAT_HEALTH] > 0 && cg.snap->ps.persistant[PERS_TEAM] != TEAM_SPECTATOR ) {
			float	dx = cg.predictedPlayerState.origin[0] - states[index]->pos.trBase[0];
			float	dy = cg.predictedPlayerState.origin[1] - states[index]->pos.trBase[1];
			float	dz = cg.predictedPlayerState.origin[2] - states[index]->pos.trBase[2];
			float	radius = states[index]->origin2[0];
			if ( dx * dx + dy * dy <= radius * radius && fabs( dz ) <= 120 ) {
				standing = states[index];
			}
		}
	}

	// capture bar when standing on a beacon
	if ( standing ) {
		vec3_t	color;
		float	width = 200, height = 3, amount;		// 29.11.2026: thinner (was 10) and lower (was y 300)

		vec4_t	track = { 0.25f, 0.28f, 0.30f, 0.6f };

		relative = CG_BeaconRelative( standing );
		if ( relative >= 0 ) {
			VectorCopy( colorAlly, color );
		} else {
			VectorCopy( colorEnemy, color );
		}
		VectorCopy( color, fill );
		fill[3] = 0.9f;
		amount = fabs( relative );
		x = 320 - width * 0.5f;
		y = 322;
		// one bar filled from the left by the control of the side that holds the
		// beacon now: blue for the own team, red for the other (it shrinks while
		// the beacon is being taken from them, then the blue part grows)
		CG_FillRect( x - 1, y - 1, width + 2, height + 2, frame );
		CG_FillRect( x, y, width, height, track );
		CG_FillRect( x, y, width * amount, height, fill );
		letter = 'A' + standing->modelindex2;
		if ( standing->generic1 == 3 ) {
			label = va( "BEACON %c: CONTESTED", letter );
		} else if ( relative >= 1 ) {
			label = va( "BEACON %c: OURS", letter );
		} else {
			label = va( "BEACON %c: CAPTURING", letter );
		}
		CG_DrawThinString( 320 - CG_DrawStrlen( label ) * 3.5f, y + height + 3, label, text, 7, 11 );
	}
}

/*
=================
CG_DrawHealthBars

WALKER: a bar of health over every robot in sight: green over the own team,
red over the others (in a game without teams all are others). The game sends
health in percent in entityState generic1 (g_active.c, ClientEndFrame).
=================
*/
#define HEALTH_BAR_HEIGHT		108		// over the robot's origin, while its top is unknown
#define HEALTH_BAR_GAP			12		// WALKER 06.12.2026: over the top of the drawn robot
#define HEALTH_BAR_DISTANCE		6000	// units, 1200 m
#define HEALTH_BAR_WIDTH		40
#define NAME_WIDTH				5.5f	// WALKER 04.12.2026: the name over the bars
#define NAME_HEIGHT				9
#define NAME_CHARS				20
#define SET_COLOR( c, r, g, b, a )	( (c)[0] = (r), (c)[1] = (g), (c)[2] = (b), (c)[3] = (a) )

void CG_DrawHealthBars( void ) {
	int				index, myTeam, team;
	const entityState_t	*state;
	centity_t		*cent;
	vec3_t			point, delta;
	float			forward, across, upward, screenX, screenY, scaleX, scaleY, distance, width, nameY;
	vec4_t			back = { 0, 0, 0, 0.6f }, fill;
	char			name[MAX_QPATH];
	trace_t			trace;

	if ( !cg_drawHealthBars.integer || !cg.snap ) {
		return;
	}
	myTeam = cg.snap->ps.persistant[PERS_TEAM];
	scaleX = CG_ProjectionScaleX();
	scaleY = CG_ProjectionScaleY();
	for ( index = 0 ; index < cg.snap->numEntities ; index++ ) {
		state = &cg.snap->entities[index];
		if ( state->eType != ET_PLAYER || ( state->eFlags & EF_DEAD ) || state->clientNum == cg.snap->ps.clientNum ) {
			continue;
		}
		cent = &cg_entities[state->number];
		// WALKER 05.12.2026: deep in the fog - hidden, as the robot itself
		if ( CG_FogDepth( cent->lerpOrigin ) > 0.15f ) {
			continue;
		}
		VectorCopy( cent->lerpOrigin, point );
		// WALKER 06.12.2026: just over the drawn robot (cg_players.c CG_NoteRobotTop),
		// not at one height for all robots: the bar hung high over the small ones
		point[2] += cg_robotTop[state->number] > 8 ? cg_robotTop[state->number] + HEALTH_BAR_GAP : HEALTH_BAR_HEIGHT;
		VectorSubtract( point, cg.refdef.vieworg, delta );
		distance = VectorLength( delta );
		forward = DotProduct( delta, cg.refdef.viewaxis[0] );
		if ( forward < 16 || distance > HEALTH_BAR_DISTANCE ) {
			continue;
		}
		// hidden behind the world (WALKER: the trace a few times a second, CG_VisibleFromView)
		if ( !CG_VisibleFromView( state->number, point, 0 ) ) {
			continue;
		}
		across = DotProduct( delta, cg.refdef.viewaxis[1] );
		upward = DotProduct( delta, cg.refdef.viewaxis[2] );
		screenX = 320 - across / forward * scaleX;
		screenY = 240 - upward / forward * scaleY;
		// a little smaller far away, never smaller than half
		width = HEALTH_BAR_WIDTH * ( distance < 600 ? 1.0f : ( distance > 2400 ? 0.5f : 1.0f - ( distance - 600 ) / 3600 ) );

		team = cgs.clientinfo[state->clientNum].team;
		if ( cgs.gametype >= GT_TEAM && myTeam == TEAM_SPECTATOR ) {
			SET_COLOR( fill, team == TEAM_BLUE ? 0.3f : 1.0f, 0.3f, team == TEAM_BLUE ? 1.0f : 0.25f, 0.95f );
		} else if ( cgs.gametype >= GT_TEAM && team == myTeam ) {
			SET_COLOR( fill, 0.25f, 0.95f, 0.3f, 0.95f );
		} else {
			SET_COLOR( fill, 1.0f, 0.25f, 0.2f, 0.95f );
		}
		CG_FillRect( screenX - width * 0.5f - 1, screenY - 1, width + 2, 6, back );
		CG_FillRect( screenX - width * 0.5f, screenY, width * Com_Clamp( 0, 100, state->generic1 ) / 100.0f, 4, fill );
		// WALKER: the shield above the structure (entityState time2, percent)
		nameY = screenY - NAME_HEIGHT - 3;
		if ( state->time2 > 0 ) {
			vec4_t	shieldColor = { 0.45f, 0.85f, 1.0f, 0.95f };
			CG_FillRect( screenX - width * 0.5f - 1, screenY - 5, width + 2, 4, back );
			CG_FillRect( screenX - width * 0.5f, screenY - 4, width * Com_Clamp( 0, 100, state->time2 ) / 100.0f, 2, shieldColor );
			nameY -= 5;
		}
		// WALKER 04.12.2026: the pilot's name over the bars, in the colour of the bar, with a shadow
		Q_strncpyz( name, cgs.clientinfo[state->clientNum].name, sizeof( name ) );
		Q_CleanStr( name );
		name[NAME_CHARS] = 0;		// the colour codes are out first, then the length is cut
		if ( name[0] ) {
			vec4_t	shadow = { 0, 0, 0, 0.8f }, nameColor;
			float	nameX = screenX - strlen( name ) * NAME_WIDTH * 0.5f;

			Vector4Copy( fill, nameColor );
			nameColor[0] = 0.4f + nameColor[0] * 0.6f;	// lighter than the bar: readable on the ground
			nameColor[1] = 0.4f + nameColor[1] * 0.6f;
			nameColor[2] = 0.4f + nameColor[2] * 0.6f;
			CG_DrawThinString( nameX + 1, nameY + 1, name, shadow, NAME_WIDTH, NAME_HEIGHT );
			CG_DrawThinString( nameX, nameY, name, nameColor, NAME_WIDTH, NAME_HEIGHT );
		}
	}

	// beacon capture: waiting for the next robot from the hangar
	if ( cgs.gametype == GT_BEACONS && myTeam != TEAM_SPECTATOR ) {
		vec4_t		color = { 1, 1, 1, 0.9f };
		// the count itself: robot icons under the structure bar (CG_DrawRobotStatus)
		if ( cg.snap->ps.stats[STAT_HEALTH] <= 0 && cg.snap->ps.stats[STAT_ROBOTS] > 1
			&& !( cg.snap->ps.stats[STAT_ROBOT_CHOICE] & ROBOT_CHOICE_OPEN ) ) {
			CG_DrawStringExt( 320 - 13 * 6, 200, "NEXT ROBOT...", color, qtrue, qtrue, 12, 16, 0 );
		}
	}
}

/*
=================
CG_AddBarrier

WALKER: the edge of the playing field (worldspawn "barrier": half its size,
square around the centre) is a wall of player clip. When the player comes
closer than BARRIER_FADE to it, a shimmering grid shows on the wall around him,
brighter as he comes closer.
=================
*/
#define BARRIER_FADE		180
#define BARRIER_SPAN		360		// half width of the shown patch
#define BARRIER_COLUMNS		9
#define BARRIER_ROWS		5

static float	barrierHalf = -1;
static float	fogInner, fogOuter;		// WALKER 05.12.2026: worldspawn "fogzone" (game G_FogThink)

// WALKER 05.12.2026: soft blue haze around the crystals of wk_spires: worldspawn
// "haze" "x y z radius x y z radius ..." (the map generator writes it), drawn as
// camera-facing sprites with an additive shader of the map
#define	MAX_HAZE		96
static vec4_t		hazes[MAX_HAZE];
static int			numHazes;
static qhandle_t	hazeShader;

static void CG_ParseHaze( const char *value ) {
	char		buffer[MAX_TOKEN_CHARS];
	char		*cursor = buffer, *token;
	int			axis;

	Q_strncpyz( buffer, value, sizeof( buffer ) );
	numHazes = 0;
	while ( numHazes < MAX_HAZE ) {
		for ( axis = 0 ; axis < 4 ; axis++ ) {
			token = COM_Parse( &cursor );
			if ( !token[0] ) {
				break;
			}
			hazes[numHazes][axis] = atof( token );
		}
		if ( axis < 4 ) {
			break;
		}
		numHazes++;
	}
	if ( numHazes ) {
		hazeShader = trap_R_RegisterShader( "textures/walker/sp_haze" );
	}
}

static void CG_ParseBarrier( void ) {
	char	key[MAX_TOKEN_CHARS], value[MAX_TOKEN_CHARS];

	barrierHalf = 0;
	fogInner = fogOuter = 0;
	bg_seaWalk = 0;
	bg_spaceFallOn = 0;
	// WALKER 05.12.2026: the renderer keeps one read position for the entity text; it goes back
	// to the start only after the end. Read to the end first, so worldspawn is the next entity
	while ( trap_GetEntityToken( key, sizeof( key ) ) ) {
	}
	if ( trap_GetEntityToken( key, sizeof( key ) ) && key[0] == '{' ) {
		while ( trap_GetEntityToken( key, sizeof( key ) ) && key[0] != '}' ) {
			if ( !trap_GetEntityToken( value, sizeof( value ) ) ) {
				break;
			}
			if ( !Q_stricmp( key, "barrier" ) ) {
				barrierHalf = atof( value );
			}
			if ( !Q_stricmp( key, "fogzone" ) ) {
				sscanf( value, "%f %f", &fogInner, &fogOuter );
			}
			if ( !Q_stricmp( key, "haze" ) ) {
				CG_ParseHaze( value );
			}
			if ( !Q_stricmp( key, "sea" ) ) {		// WALKER 05.12.2026: robots walk on the sea bottom
				bg_seaWalk = atoi( value );
			}
			if ( !Q_stricmp( key, "spacefall" ) ) {	// WALKER 06.12.2026: a station in space
				bg_spaceFallOn = sscanf( value, "%f %f %f %f", &bg_spaceFall[0], &bg_spaceFall[1], &bg_spaceFall[2],
					&bg_spaceFall[3] ) == 4;
			}
		}
	}
	while ( trap_GetEntityToken( key, sizeof( key ) ) ) {	// leave the position at the start
	}
	if ( fogOuter > fogInner ) {
		CG_Printf( "fog zone %g - %g\n", fogInner, fogOuter );
	}
}

/*
=================
CG_FogDepth and CG_DrawFogWarning

WALKER 05.12.2026: how deep a point is in the fog at the edge of the map (0 - not in it,
1 - at the wall in its depth). The player in the fog sees a purple veil, thicker the deeper,
and a blinking warning; the bars and names over robots deep in the fog are not drawn (the
fog hides them, cg_drawHealthBars).
=================
*/
float CG_FogDepth( const vec3_t point ) {
	float	depth;

	if ( barrierHalf < 0 ) {
		CG_ParseBarrier();
	}
	if ( fogOuter <= fogInner ) {
		return 0;
	}
	depth = fabs( point[0] ) > fabs( point[1] ) ? fabs( point[0] ) : fabs( point[1] );
	depth = ( depth - fogInner ) / ( fogOuter - fogInner );
	return depth < 0 ? 0 : ( depth > 1 ? 1 : depth );
}

/*
=================
CG_ParseWorldspawn

WALKER 05.12.2026: the worldspawn keys right after the map is loaded (CG_Init): "sea" changes the
movement (pmove walks on the bottom), so the prediction needs it before the first frame
=================
*/
void CG_ParseWorldspawn( void ) {
	CG_ParseBarrier();
}

void CG_DrawFogWarning( void ) {
	float	depth;
	vec4_t	veil = { 0.45f, 0.12f, 0.75f, 0 };
	vec4_t	color = { 1.0f, 0.75f, 1.0f, 1 };

	if ( !cg.snap || cg.snap->ps.persistant[PERS_TEAM] == TEAM_SPECTATOR || ( cg.snap->ps.pm_flags & PMF_FOLLOW )
		|| cg.snap->ps.stats[STAT_HEALTH] <= 0 ) {
		return;
	}
	// WALKER 05.12.2026: the robot is drowning in the sea (STAT_SEA, game G_SeaSink)
	if ( cg.snap->ps.stats[STAT_SEA] > 0 && cg.snap->ps.stats[STAT_SEA] < 1000 ) {
		vec4_t	water = { 0.05f, 0.18f, 0.4f, 0 };
		vec4_t	text = { 0.75f, 0.9f, 1.0f, 1 };

		water[3] = 0.2f + 0.45f * cg.snap->ps.stats[STAT_SEA] / 1000.0f;
		CG_FillRect( 0, 0, 640, 480, water );
		text[3] = ( cg.time / 300 ) & 1 ? 1.0f : 0.55f;
		CG_DrawStringExt( 320 - 15 * 7, 140, "YOU ARE SINKING!", text, qtrue, qtrue, 15, 20, 0 );
		CG_DrawStringExt( 320 - 13 * 7, 166, "GET OUT OF THE WATER", text, qtrue, qtrue, 13, 16, 0 );
		return;
	}
	// WALKER 06.12.2026: fell from the station (STAT_SPACE, game G_SpaceFall): red glow of the plasma
	if ( cg.snap->ps.stats[STAT_SPACE] > 0 && cg.snap->ps.stats[STAT_SPACE] < 1000 ) {
		vec4_t	plasma = { 1.0f, 0.25f, 0.05f, 0 };
		vec4_t	text = { 1.0f, 0.85f, 0.6f, 1 };
		float	share = cg.snap->ps.stats[STAT_SPACE] / 1000.0f;

		if ( share > SPACE_PLASMA ) {
			plasma[3] = 0.35f * ( share - SPACE_PLASMA ) / ( 1 - SPACE_PLASMA ) * ( 0.85f + 0.15f * sin( cg.time * 0.03f ) );
			CG_FillRect( 0, 0, 640, 480, plasma );
		}
		text[3] = ( cg.time / 300 ) & 1 ? 1.0f : 0.55f;
		CG_DrawStringExt( 320 - 16 * 7, 60, "LOST IN SPACE!", text, qtrue, qtrue, 16, 22, 0 );
		return;
	}
	depth = CG_FogDepth( cg.snap->ps.origin );
	if ( depth <= 0 ) {
		return;
	}
	veil[3] = 0.12f + 0.5f * depth;
	CG_FillRect( 0, 0, 640, 480, veil );
	color[3] = ( cg.time / 300 ) & 1 ? 1.0f : 0.55f;
	CG_DrawStringExt( 320 - 15 * 7, 140, "THE FOG KILLS!", color, qtrue, qtrue, 15, 20, 0 );
	CG_DrawStringExt( 320 - 13 * 6, 166, "GO BACK TO THE FIELD", color, qtrue, qtrue, 13, 16, 0 );
}


/*
================
CG_AddHaze

two sprites a crystal: a wide faint one and a smaller brighter one, breathing slowly
================
*/
static void CG_AddHaze( void ) {
	int			index, layer;
	refEntity_t	sprite;
	float		pulse;

	if ( !numHazes || !hazeShader ) {
		return;
	}
	for ( index = 0 ; index < numHazes ; index++ ) {
		if ( Distance( cg.refdef.vieworg, hazes[index] ) > 3200 ) {
			continue;
		}
		pulse = 0.85f + 0.15f * sin( cg.time * 0.0011f + index * 1.7f );
		for ( layer = 0 ; layer < 2 ; layer++ ) {
			memset( &sprite, 0, sizeof( sprite ) );
			sprite.reType = RT_SPRITE;
			VectorCopy( hazes[index], sprite.origin );
			VectorCopy( hazes[index], sprite.oldorigin );
			sprite.radius = hazes[index][3] * ( layer ? 0.55f : 1.0f ) * ( 0.95f + 0.05f * pulse );
			sprite.rotation = ( index * 37 + layer * 90 ) % 360 + cg.time * ( layer ? 0.004f : -0.002f );
			sprite.customShader = hazeShader;
			sprite.shaderRGBA[0] = sprite.shaderRGBA[1] = sprite.shaderRGBA[2] = (byte)( 255 * pulse * ( layer ? 0.8f : 0.55f ) );
			sprite.shaderRGBA[3] = 255;
			trap_R_AddRefEntityToScene( &sprite );
		}
	}
}

void CG_AddBarrier( void ) {
	int			side, column, row, index;
	float		distance, closeness, along, height;
	vec3_t		eye, corner;
	polyVert_t	grid[BARRIER_ROWS][BARRIER_COLUMNS], quad[4];

	if ( barrierHalf < 0 ) {
		CG_ParseBarrier();
	}
	CG_AddHaze();
	if ( barrierHalf <= 0 || !cg.snap ) {
		return;
	}
	VectorCopy( cg.refdef.vieworg, eye );
	for ( side = 0 ; side < 4 ; side++ ) {
		int		axis = side < 2 ? 0 : 1;			// the wall is across this axis
		float	sign = ( side & 1 ) ? -1.0f : 1.0f;
		float	wall = sign * barrierHalf;

		distance = fabs( wall - eye[axis] );
		if ( distance > BARRIER_FADE || fabs( eye[axis] ) > barrierHalf + 8 ) {
			continue;
		}
		closeness = 1.0f - distance / BARRIER_FADE;
		for ( row = 0 ; row < BARRIER_ROWS ; row++ ) {
			for ( column = 0 ; column < BARRIER_COLUMNS ; column++ ) {
				polyVert_t	*vert = &grid[row][column];
				float		strength, reach;

				along = eye[!axis] + ( (float)column / ( BARRIER_COLUMNS - 1 ) * 2 - 1 ) * BARRIER_SPAN;
				height = eye[2] - 120 + (float)row / ( BARRIER_ROWS - 1 ) * 360;
				corner[axis] = wall;
				corner[!axis] = along;
				corner[2] = height;
				VectorCopy( corner, vert->xyz );
				vert->st[0] = along / 64.0f;
				vert->st[1] = height / 64.0f;
				// brightest in front of the player, fading out around
				reach = Distance( corner, eye ) / BARRIER_SPAN;
				strength = closeness * Com_Clamp( 0, 1, 1.2f - reach );
				vert->modulate[0] = (byte)( 90 * strength );
				vert->modulate[1] = (byte)( 190 * strength );
				vert->modulate[2] = (byte)( 255 * strength );
				vert->modulate[3] = 255;
			}
		}
		for ( row = 0 ; row < BARRIER_ROWS - 1 ; row++ ) {
			for ( column = 0 ; column < BARRIER_COLUMNS - 1 ; column++ ) {
				quad[0] = grid[row][column];
				quad[1] = grid[row][column + 1];
				quad[2] = grid[row + 1][column + 1];
				quad[3] = grid[row + 1][column];
				for ( index = 0 ; index < 4 ; index++ ) {
					if ( quad[index].modulate[0] || quad[index].modulate[1] || quad[index].modulate[2] ) {
						break;
					}
				}
				if ( index < 4 ) {
					trap_R_AddPolyToScene( cgs.media.barrierShader, 4, quad );
				}
			}
		}
	}
}


/*
=================
CG_RobotChoiceWaiting

WALKER: the player waits for the drop (the choice of the robot, g_robots.c)
=================
*/
qboolean CG_RobotChoiceWaiting( void ) {
	return cg.snap && cg.snap->ps.clientNum == cg.clientNum
		&& ( cg.snap->ps.stats[STAT_ROBOT_CHOICE] & ROBOT_CHOICE_WAITING ) != 0;
}

/*
=================
CG_BattleResultFrame

WALKER 04.12.2026: after the battle (the intermission, the results "wstats" came) the
screen of the results of the ui (ui_battleresult.c, console command "battleresult");
again a second after it was closed while the intermission goes on
=================
*/
void CG_BattleResultFrame( void ) {
	static int	lastRequest;

	if ( !cg.snap || !cg.battleResults || cg.snap->ps.pm_type != PM_INTERMISSION || cg.demoPlayback ) {
		return;
	}
	if ( trap_Key_GetCatcher() & ( KEYCATCH_UI | KEYCATCH_CONSOLE ) ) {
		lastRequest = cg.time;
		return;
	}
	if ( lastRequest <= cg.time && cg.time - lastRequest < 1000 ) {
		return;
	}
	lastRequest = cg.time;
	trap_SendConsoleCommand( "battleresult\n" );
}

/*
=================
CG_RobotChoiceFrame

WALKER (29.11.2026): the choice of the robot before a drop. The server tells in
stats[STAT_ROBOT_CHOICE] when it is open (at the start of a battle, after the loss of a
robot); the cards are a menu of the ui (ui_robotchoice.c): it gets the state in the cvar
cg_robotChoice ("<stat> <team>", "0 ..." - closed) and is opened by the console command
"robotchoice", again when it was closed while the choice is still open. After a loss
the cards come one second later: the player sees his robot fall. 02.12.2026: the change
of the robot in the battle (key R, ROBOT_CHOICE_SWITCH) opens them at once.
=================
*/
void CG_RobotChoiceFrame( void ) {
	static char	lastValue[32];
	static int	openSince, lastRequest;
	char		value[32];
	int			state;
	qboolean	open;

	if ( !cg.snap ) {
		return;
	}
	state = cg.snap->ps.stats[STAT_ROBOT_CHOICE] & 0xffff;
	open = ( state & ROBOT_CHOICE_OPEN ) && cg.snap->ps.clientNum == cg.clientNum && !cg.demoPlayback
		&& cg.snap->ps.pm_type != PM_INTERMISSION;
	Com_sprintf( value, sizeof( value ), "%i %i", open ? state : 0, cgs.clientinfo[cg.clientNum].team );
	if ( strcmp( value, lastValue ) ) {
		Q_strncpyz( lastValue, value, sizeof( lastValue ) );
		trap_Cvar_Set( "cg_robotChoice", value );
	}
	if ( !open ) {
		openSince = 0;
		return;
	}
	if ( !openSince || openSince > cg.time ) {
		openSince = cg.time;
	}
	if ( !( state & ( ROBOT_CHOICE_WAITING | ROBOT_CHOICE_SWITCH ) ) && cg.time - openSince < 1000 ) {
		return;
	}
	if ( trap_Key_GetCatcher() & ( KEYCATCH_UI | KEYCATCH_CONSOLE ) ) {
		return;
	}
	if ( lastRequest <= cg.time && cg.time - lastRequest < 500 ) {
		return;
	}
	lastRequest = cg.time;
	trap_SendConsoleCommand( "robotchoice\n" );
}
