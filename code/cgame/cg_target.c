/*
===========================================================================
WALKER: target lock and weapon labels.

The nearest enemy robot in sight and within the range of the own weapons is
taken into a frame and held while it stays valid (alive, in range);
"locknext" (TAB) moves the frame to the next one by distance. Under the frame:
the distance (1 unit = 1 m) and the damage done to this robot so far (server
command "dmg <client> <total>", g_combat.c; reset when it gets a new robot).

30.11.2026: a target hidden behind the world (no point of the robot seen: middle,
top, bottom) keeps the frame, drawn grey with its labels. After TARGET_KEEP_HIDDEN
of hiding it gives the frame up to a visible enemy ahead, if there is one.

Behind each own weapon (at its mount, the camera looks from behind) its name,
range and damage per shot are written; grey when the target in the frame is out of
its range. Such a weapon does not fire (29.11.2026): the server gets the target
("lock <client>") and checks the distance itself (g_robots.c, G_RobotFire).

This file is part of WALKER, based on the Quake III Arena source code
(GPL v2, see COPYING.txt).
===========================================================================
*/
#include "cg_local.h"

#define TARGET_KEEP_HIDDEN		1500	// msec of hiding after which a visible enemy ahead takes the frame
#define TARGET_CONE				0.5f	// a new target: within 60 degrees of the view
#define TARGET_BOX_HALF			22		// frame around the robot: half width
#define TARGET_BOX_BOTTOM		-24
#define TARGET_BOX_TOP			60
#define	DAMAGE_GLOW_TIME		600		// WALKER 03.12.2026: msec the damage number glows green after a hit

static int		targetClient = -1;		// in the frame, -1 none
static int		targetSeenTime;
static int		targetDamage[MAX_CLIENTS];
static int		targetDamageTime[MAX_CLIENTS];	// WALKER 03.12.2026: cg.time of the last rise: the number glows green
static vec3_t	slotLabelOrigin[ROBOT_MAX_SLOTS];
static int		slotLabelFrame[ROBOT_MAX_SLOTS];	// cg.clientFrame of the last placement


/*
=================
CG_TargetDamage

server command "dmg <client> <total>"
=================
*/
void CG_TargetDamage( int clientNum, int total ) {
	if ( clientNum >= 0 && clientNum < MAX_CLIENTS ) {
		if ( total > targetDamage[clientNum] ) {
			targetDamageTime[clientNum] = cg.time;
		}
		targetDamage[clientNum] = total;
	}
}


/*
=================
CG_WeaponReach

the longest range of the own weapons
=================
*/
static int CG_WeaponReach( void ) {
	clientInfo_t	*ci = &cgs.clientinfo[cg.snap->ps.clientNum];
	int				slot, reach = 0;

	for ( slot = 0; slot < ROBOT_MAX_SLOTS; slot++ ) {
		if ( ci->slotWeapons[slot] >= 0 && ci->slotWeapons[slot] < RWEAPON_COUNT && bg_robotWeapons[ci->slotWeapons[slot]].range > reach ) {
			reach = bg_robotWeapons[ci->slotWeapons[slot]].range;
		}
	}
	return reach;
}


/*
=================
CG_TargetEntity

the robot of a client in the current snapshot, NULL when not there or dead
(the entity whose number is the client number: a corpse has the clientNum too)
=================
*/
static centity_t *CG_TargetEntity( int clientNum ) {
	int		index;

	for ( index = 0; index < cg.snap->numEntities; index++ ) {
		entityState_t	*state = &cg.snap->entities[index];
		if ( state->eType == ET_PLAYER && state->number == clientNum ) {
			return ( state->eFlags & EF_DEAD ) ? NULL : &cg_entities[state->number];
		}
	}
	return NULL;
}


/*
=================
CG_TargetEnemy
=================
*/
static qboolean CG_TargetEnemy( int clientNum ) {
	if ( clientNum == cg.snap->ps.clientNum ) {
		return qfalse;
	}
	if ( cgs.gametype >= GT_TEAM && cgs.clientinfo[clientNum].team == cg.snap->ps.persistant[PERS_TEAM] ) {
		return qfalse;
	}
	return cgs.clientinfo[clientNum].infoValid;
}


/*
=================
CG_TargetVisible
=================
*/
static qboolean CG_TargetVisible( centity_t *cent ) {
	static const float	heights[3] = { 24, 52, -8 };	// middle, top, bottom of the robot (the frame: -24..60)
	vec3_t		point;
	int			index;

	for ( index = 0; index < 3; index++ ) {
		VectorCopy( cent->lerpOrigin, point );
		point[2] += heights[index];
		if ( CG_VisibleFromView( cent->currentState.number, point, 1 + index ) ) {	// traced a few times a second
			return qtrue;
		}
	}
	return qfalse;
}


/*
=================
CG_TargetDistance
=================
*/
static float CG_TargetDistance( centity_t *cent ) {
	// metres, as the weapon ranges and the frame label
	return Distance( cent->lerpOrigin, cg.predictedPlayerState.origin ) / ROBOT_UNITS_PER_METRE;
}


/*
=================
CG_TargetCandidates

enemies in sight and in range, nearest first; with cone, only those ahead
=================
*/
static int CG_TargetCandidates( int *list, float *distances, qboolean cone ) {
	int		index, count = 0, reach = CG_WeaponReach();

	for ( index = 0; index < cg.snap->numEntities; index++ ) {
		entityState_t	*state = &cg.snap->entities[index];
		centity_t		*cent;
		vec3_t			delta;
		float			distance;
		int				position;

		if ( state->eType != ET_PLAYER || ( state->eFlags & EF_DEAD ) || !CG_TargetEnemy( state->clientNum ) ) {
			continue;
		}
		cent = &cg_entities[state->number];
		distance = CG_TargetDistance( cent );
		if ( distance > reach ) {
			continue;
		}
		VectorSubtract( cent->lerpOrigin, cg.refdef.vieworg, delta );
		VectorNormalize( delta );
		if ( cone && DotProduct( delta, cg.refdef.viewaxis[0] ) < TARGET_CONE ) {
			continue;
		}
		if ( !CG_TargetVisible( cent ) ) {
			continue;
		}
		// insert by distance
		for ( position = count; position > 0 && distances[position - 1] > distance; position-- ) {
			list[position] = list[position - 1];
			distances[position] = distances[position - 1];
		}
		list[position] = state->clientNum;
		distances[position] = distance;
		count++;
	}
	return count;
}


static qboolean CG_WorldToScreen( const vec3_t point, float *screenX, float *screenY );

/*
=================
CG_TargetUnderCrosshair

the nearest visible enemy whose frame (the box drawn around the robot) holds the
crosshair, -1 when none; up to the distance a target is kept at
=================
*/
static int CG_TargetUnderCrosshair( void ) {
	int		index, best = -1;
	float	bestDistance = 0, reach = CG_WeaponReach() * 1.25f;
	float	crossX = 320 + cg_crosshairX.integer, crossY = 240 + cg_crosshairY.integer;	// as CG_DrawCrosshair

	for ( index = 0; index < cg.snap->numEntities; index++ ) {
		entityState_t	*state = &cg.snap->entities[index];
		centity_t		*cent;
		vec3_t			low, high;
		float			distance, lowX, lowY, highX, highY, halfWidth;

		if ( state->eType != ET_PLAYER || state->number != state->clientNum || ( state->eFlags & EF_DEAD )
			|| !CG_TargetEnemy( state->clientNum ) ) {
			continue;
		}
		cent = &cg_entities[state->number];
		distance = CG_TargetDistance( cent );
		if ( distance > reach || ( best >= 0 && distance >= bestDistance ) ) {
			continue;
		}
		VectorCopy( cent->lerpOrigin, low );
		VectorCopy( cent->lerpOrigin, high );
		low[2] += TARGET_BOX_BOTTOM;
		high[2] += TARGET_BOX_TOP;
		if ( !CG_WorldToScreen( low, &lowX, &lowY ) || !CG_WorldToScreen( high, &highX, &highY ) ) {
			continue;
		}
		// the half width on the screen by the height of the box; at least 6 points to hit
		halfWidth = ( lowY - highY ) * TARGET_BOX_HALF / ( TARGET_BOX_TOP - TARGET_BOX_BOTTOM );
		if ( halfWidth < 6 ) {
			halfWidth = 6;
		}
		if ( crossX < lowX - halfWidth || crossX > lowX + halfWidth || crossY < highY - 3 || crossY > lowY + 3 ) {
			continue;
		}
		if ( !CG_TargetVisible( cent ) ) {
			continue;
		}
		best = state->clientNum;
		bestDistance = distance;
	}
	return best;
}

/*
=================
CG_TargetUpdate

the enemy under the crosshair takes the frame (27.11.2026); otherwise the target is
kept while it is valid, and without one the nearest enemy ahead is taken
=================
*/
static void CG_TargetChoose( void );

// WALKER 29.11.2026: the server is told the target in the frame ("lock <client>",
// g_cmds.c): a weapon whose range is shorter than the distance to it (its label is
// grey) does not fire (g_robots.c, G_RobotFire)
static int		targetSent = -2;

void CG_TargetUpdate( void ) {
	CG_TargetChoose();
	if ( targetClient != targetSent && cg.snap ) {
		trap_SendClientCommand( va( "lock %i", targetClient ) );
		targetSent = targetClient;
	}
}

static void CG_TargetChoose( void ) {
	centity_t	*cent;
	int			list[MAX_CLIENTS];
	float		distances[MAX_CLIENTS];
	int			under;

	if ( !cg.snap || cg.snap->ps.persistant[PERS_TEAM] == TEAM_SPECTATOR || cg.snap->ps.stats[STAT_HEALTH] <= 0 ) {
		targetClient = -1;
		return;
	}
	under = CG_TargetUnderCrosshair();
	if ( under >= 0 && under != targetClient ) {
		targetClient = under;
		targetSeenTime = cg.time;
	}
	if ( targetClient >= 0 ) {
		cent = CG_TargetEntity( targetClient );
		if ( !cent || !CG_TargetEnemy( targetClient ) || CG_TargetDistance( cent ) > CG_WeaponReach() * 1.25f ) {
			targetClient = -1;
		} else if ( CG_TargetVisible( cent ) ) {
			targetSeenTime = cg.time;
		} else if ( cg.time - targetSeenTime > TARGET_KEEP_HIDDEN && CG_TargetCandidates( list, distances, qtrue ) > 0 ) {
			// hidden long enough: a visible enemy ahead takes the frame (none - the grey frame stays)
			targetClient = list[0];
			targetSeenTime = cg.time;
		}
	}
	if ( targetClient < 0 && CG_TargetCandidates( list, distances, qtrue ) > 0 ) {
		targetClient = list[0];
		targetSeenTime = cg.time;
	}
}


/*
=================
CG_TargetNext_f

"locknext" (TAB): the next target in range by distance
=================
*/
void CG_TargetNext_f( void ) {
	int		list[MAX_CLIENTS];
	float	distances[MAX_CLIENTS];
	int		count, index;

	if ( !cg.snap ) {
		return;
	}
	count = CG_TargetCandidates( list, distances, qfalse );
	if ( !count ) {
		return;
	}
	for ( index = 0; index < count; index++ ) {
		if ( list[index] == targetClient ) {
			break;
		}
	}
	targetClient = list[( index + 1 ) % count];		// not found: index == count, takes the nearest
	targetSeenTime = cg.time;
}


/*
=================
CG_WorldToScreen
=================
*/
static qboolean CG_WorldToScreen( const vec3_t point, float *screenX, float *screenY ) {
	vec3_t	delta;
	float	forward;

	VectorSubtract( point, cg.refdef.vieworg, delta );
	forward = DotProduct( delta, cg.refdef.viewaxis[0] );
	if ( forward < 4 ) {
		return qfalse;
	}
	// in the virtual 640 x 480 of CG_AdjustFrom640 (on a wide screen x goes beyond 0..640)
	*screenX = 320 - DotProduct( delta, cg.refdef.viewaxis[1] ) / forward * CG_ProjectionScaleX();
	*screenY = 240 - DotProduct( delta, cg.refdef.viewaxis[2] ) / forward * CG_ProjectionScaleY();
	return qtrue;
}


/*
=================
CG_TargetDistanceNow

distance to the target in the frame, -1 without one
=================
*/
static float CG_TargetDistanceNow( void ) {
	centity_t	*cent;

	if ( targetClient < 0 || !cg.snap ) {
		return -1;
	}
	cent = CG_TargetEntity( targetClient );
	return cent ? CG_TargetDistance( cent ) : -1;
}


/*
=================
CG_TargetBeyond

WALKER 29.11.2026: the target in the frame is farther than the range of the weapon:
its label is grey and it holds fire (the server does the same, G_RobotFire)
=================
*/
qboolean CG_TargetBeyond( int weaponType ) {
	float	distance = CG_TargetDistanceNow();

	if ( weaponType < 0 || weaponType >= RWEAPON_COUNT ) {
		return qfalse;
	}
	return distance >= 0 && distance > bg_robotWeapons[weaponType].range;
}


/*
=================
CG_DrawTarget

corner brackets around the target, distance and damage done under them;
grey when the target is hidden behind the world (30.11.2026)
=================
*/
void CG_DrawTarget( void ) {
	static const vec4_t	seenFrameColor = { 1.0f, 0.3f, 0.2f, 0.95f };
	static const vec4_t	seenTextColor = { 1.0f, 0.85f, 0.75f, 1.0f };
	static const vec4_t	hiddenFrameColor = { 0.6f, 0.6f, 0.6f, 0.85f };
	static const vec4_t	hiddenTextColor = { 0.7f, 0.7f, 0.7f, 0.9f };
	const float	*frameColor, *textColor;
	centity_t	*cent;
	float		left = 640, right = 0, top = 480, bottom = 0, x, y, length;
	int			corner, projected = 0;
	vec3_t		point;

	if ( targetClient < 0 || !cg.snap ) {
		return;
	}
	cent = CG_TargetEntity( targetClient );
	if ( !cent ) {
		return;
	}
	if ( CG_TargetVisible( cent ) ) {
		frameColor = seenFrameColor;
		textColor = seenTextColor;
	} else {
		frameColor = hiddenFrameColor;
		textColor = hiddenTextColor;
	}
	for ( corner = 0; corner < 8; corner++ ) {
		point[0] = cent->lerpOrigin[0] + ( ( corner & 1 ) ? TARGET_BOX_HALF : -TARGET_BOX_HALF );
		point[1] = cent->lerpOrigin[1] + ( ( corner & 2 ) ? TARGET_BOX_HALF : -TARGET_BOX_HALF );
		point[2] = cent->lerpOrigin[2] + ( ( corner & 4 ) ? TARGET_BOX_TOP : TARGET_BOX_BOTTOM );
		if ( !CG_WorldToScreen( point, &x, &y ) ) {
			continue;
		}
		projected++;
		if ( x < left ) left = x;
		if ( x > right ) right = x;
		if ( y < top ) top = y;
		if ( y > bottom ) bottom = y;
	}
	if ( projected < 8 ) {
		return;
	}
	length = ( right - left < bottom - top ? right - left : bottom - top ) * 0.25f;
	if ( length < 4 ) {
		length = 4;
	}
	CG_FillRect( left, top, length, 2, frameColor );
	CG_FillRect( left, top, 2, length, frameColor );
	CG_FillRect( right - length, top, length, 2, frameColor );
	CG_FillRect( right - 2, top, 2, length, frameColor );
	CG_FillRect( left, bottom - 2, length, 2, frameColor );
	CG_FillRect( left, bottom - length, 2, length, frameColor );
	CG_FillRect( right - length, bottom - 2, length, 2, frameColor );
	CG_FillRect( right - 2, bottom - length, 2, length, frameColor );

	{
		const char	*distance = va( "%i m", (int)CG_TargetDistance( cent ) );
		CG_DrawThinString( ( left + right ) * 0.5f - strlen( distance ) * 3, bottom + 3, distance, textColor, 6, 10 );
	}
	if ( targetDamage[targetClient] > 0 ) {
		const char	*damage = va( "DMG %i", targetDamage[targetClient] );
		float		textX = ( left + right ) * 0.5f - strlen( damage ) * 3;
		int			since = cg.time - targetDamageTime[targetClient];
		vec4_t		color;

		// WALKER 03.12.2026: hits - the number glows green, then back to the colour of the frame
		Vector4Copy( textColor, color );
		if ( targetDamageTime[targetClient] > 0 && since >= 0 && since < DAMAGE_GLOW_TIME ) {
			static const float	green[3] = { 0.35f, 1.0f, 0.45f };
			float	share = 1.0f - (float)since / DAMAGE_GLOW_TIME;
			vec4_t	glow;
			int		index;

			share = share * share * ( 3 - 2 * share );		// smooth
			for ( index = 0; index < 3; index++ ) {
				color[index] = textColor[index] + ( green[index] - textColor[index] ) * share;
				glow[index] = green[index];
			}
			color[3] = 1;
			glow[3] = 0.35f * share;
			// the glow: the number a pixel round it, faint
			CG_DrawThinString( textX - 1, bottom + 14, damage, glow, 6, 10 );
			CG_DrawThinString( textX + 1, bottom + 14, damage, glow, 6, 10 );
			CG_DrawThinString( textX, bottom + 13, damage, glow, 6, 10 );
			CG_DrawThinString( textX, bottom + 15, damage, glow, 6, 10 );
		}
		CG_DrawThinString( textX, bottom + 14, damage, color, 6, 10 );
	}
}


/*
=================
CG_PlaceWeaponLabel

the mount of an own weapon this frame (cg_weapons.c, CG_AddRobotWeapons)
=================
*/
void CG_PlaceWeaponLabel( int slot, const vec3_t origin ) {
	if ( slot >= 0 && slot < ROBOT_MAX_SLOTS ) {
		VectorCopy( origin, slotLabelOrigin[slot] );
		slotLabelFrame[slot] = cg.clientFrame;
	}
}


/*
=================
CG_DrawWeaponLabels

range, damage and magazine behind each own weapon; grey when the target is out of its range.
01.12.2026: the labels stand outward of the robot - those of a weapon on the left of the
screen end WEAPON_LABEL_GAP to the left of its mount, those on the right begin as far to
the right (before: centred on the mount, over the model)
=================
*/
#define WEAPON_LABEL_GAP	30		// virtual 640 x 480 units between the mount and the labels

static void CG_DrawWeaponLabelLine( float x, float y, int side, const char *text, const float *color ) {
	float	width = strlen( text ) * 6;

	CG_DrawThinString( side < 0 ? x - WEAPON_LABEL_GAP - width : x + WEAPON_LABEL_GAP, y, text, color, 6, 10 );
}

void CG_DrawWeaponLabels( void ) {
	static const vec4_t	readyColor = { 1.0f, 0.85f, 0.4f, 0.95f };
	static const vec4_t	farColor = { 0.55f, 0.55f, 0.55f, 0.8f };
	clientInfo_t	*ci;
	float			x, y, centerX, centerY;
	int				slot, side;

	if ( !cg.snap || cg.snap->ps.persistant[PERS_TEAM] == TEAM_SPECTATOR || cg.snap->ps.stats[STAT_HEALTH] <= 0
		|| !cg.renderingThirdPerson ) {
		return;
	}
	ci = &cgs.clientinfo[cg.snap->ps.clientNum];
	if ( !CG_WorldToScreen( cg.predictedPlayerState.origin, &centerX, &centerY ) ) {
		centerX = SCREEN_WIDTH * 0.5f;
	}
	for ( slot = 0; slot < ROBOT_MAX_SLOTS; slot++ ) {
		int			type = ci->slotWeapons[slot];
		const char	*range, *damage;
		const float	*color;

		if ( type < 0 || type >= RWEAPON_COUNT || slotLabelFrame[slot] != cg.clientFrame ) {
			continue;
		}
		if ( !CG_WorldToScreen( slotLabelOrigin[slot], &x, &y ) ) {
			continue;
		}
		color = CG_TargetBeyond( type ) ? farColor : readyColor;
		side = x < centerX ? -1 : 1;
		CG_DrawWeaponLabelLine( x, y - 23, side, bg_robotWeapons[type].title, color );
		range = va( "%i m", bg_robotWeapons[type].range );
		CG_DrawWeaponLabelLine( x, y - 12, side, range, color );
		damage = va( "%i", BG_WeaponDamage( type, ci->slotLevels[slot] ) );
		CG_DrawWeaponLabelLine( x, y - 1, side, damage, color );
		// magazine (30.11.2026): shots left, or in red the seconds of the reload left
		{
			static const vec4_t	reloadColor = { 1.0f, 0.45f, 0.3f, 0.95f };
			int			reloadLeft, ammo = CG_OwnSlotAmmo( slot, &reloadLeft );
			const char	*text;

			if ( reloadLeft > 0 ) {
				text = va( "%i.%i s", reloadLeft / 1000, ( reloadLeft / 100 ) % 10 );	// short: two labels stand close
				CG_DrawWeaponLabelLine( x, y + 10, side, text, reloadColor );
			} else {
				text = va( "%i/%i", ammo, bg_robotWeapons[type].clip );
				CG_DrawWeaponLabelLine( x, y + 10, side, text, color );
			}
		}
	}
}
