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
//
// ui_players.c

#include "ui_local.h"


#define UI_TIMER_GESTURE		2300
#define UI_TIMER_JUMP			1000
#define UI_TIMER_LAND			130
#define UI_TIMER_WEAPON_SWITCH	300
#define UI_TIMER_ATTACK			500
#define	UI_TIMER_MUZZLE_FLASH	20
#define	UI_TIMER_WEAPON_DELAY	250

#define JUMP_HEIGHT				56

#define SWINGSPEED				0.3f

#define SPIN_SPEED				0.9f
#define COAST_TIME				1000


static int			dp_realtime;
static float		jumpHeight;


/*
===============
UI_PlayerInfo_SetWeapon
===============
*/
static void UI_PlayerInfo_SetWeapon( playerInfo_t *pi, weapon_t weaponNum ) {
	gitem_t *	item;
	char		path[MAX_QPATH];

	pi->currentWeapon = weaponNum;
tryagain:
	pi->realWeapon = weaponNum;
	pi->weaponModel = 0;
	pi->barrelModel = 0;
	pi->flashModel = 0;

	if ( weaponNum == WP_NONE ) {
		return;
	}

	for ( item = bg_itemlist + 1; item->classname ; item++ ) {
		if ( item->giType != IT_WEAPON ) {
			continue;
		}
		if ( item->giTag == weaponNum ) {
			break;
		}
	}

	if ( item->classname ) {
		pi->weaponModel = trap_R_RegisterModel( item->world_model[0] );
	}

	if( pi->weaponModel == 0 ) {
		if( weaponNum == WP_MACHINEGUN ) {
			weaponNum = WP_NONE;
			goto tryagain;
		}
		weaponNum = WP_MACHINEGUN;
		goto tryagain;
	}

	if ( weaponNum == WP_MACHINEGUN || weaponNum == WP_GAUNTLET || weaponNum == WP_BFG ) {
		strcpy( path, item->world_model[0] );
		COM_StripExtension( path, path );
		strcat( path, "_barrel.md3" );
		pi->barrelModel = trap_R_RegisterModel( path );
	}

	strcpy( path, item->world_model[0] );
	COM_StripExtension( path, path );
	strcat( path, "_flash.md3" );
	pi->flashModel = trap_R_RegisterModel( path );

	switch( weaponNum ) {
	case WP_GAUNTLET:
		MAKERGB( pi->flashDlightColor, 0.6f, 0.6f, 1 );
		break;

	case WP_MACHINEGUN:
		MAKERGB( pi->flashDlightColor, 1, 1, 0 );
		break;

	case WP_SHOTGUN:
		MAKERGB( pi->flashDlightColor, 1, 1, 0 );
		break;

	case WP_GRENADE_LAUNCHER:
		MAKERGB( pi->flashDlightColor, 1, 0.7f, 0.5f );
		break;

	case WP_ROCKET_LAUNCHER:
		MAKERGB( pi->flashDlightColor, 1, 0.75f, 0 );
		break;

	case WP_LIGHTNING:
		MAKERGB( pi->flashDlightColor, 0.6f, 0.6f, 1 );
		break;

	case WP_RAILGUN:
		MAKERGB( pi->flashDlightColor, 1, 0.5f, 0 );
		break;

	case WP_PLASMAGUN:
		MAKERGB( pi->flashDlightColor, 0.6f, 0.6f, 1 );
		break;

	case WP_BFG:
		MAKERGB( pi->flashDlightColor, 1, 0.7f, 1 );
		break;

	case WP_GRAPPLING_HOOK:
		MAKERGB( pi->flashDlightColor, 0.6f, 0.6f, 1 );
		break;

	default:
		MAKERGB( pi->flashDlightColor, 1, 1, 1 );
		break;
	}
}


/*
===============
UI_ForceLegsAnim
===============
*/
static void UI_ForceLegsAnim( playerInfo_t *pi, int anim ) {
	pi->legsAnim = ( ( pi->legsAnim & ANIM_TOGGLEBIT ) ^ ANIM_TOGGLEBIT ) | anim;

	if ( anim == LEGS_JUMP ) {
		pi->legsAnimationTimer = UI_TIMER_JUMP;
	}
}


/*
===============
UI_SetLegsAnim
===============
*/
static void UI_SetLegsAnim( playerInfo_t *pi, int anim ) {
	if ( pi->pendingLegsAnim ) {
		anim = pi->pendingLegsAnim;
		pi->pendingLegsAnim = 0;
	}
	UI_ForceLegsAnim( pi, anim );
}


/*
===============
UI_ForceTorsoAnim
===============
*/
static void UI_ForceTorsoAnim( playerInfo_t *pi, int anim ) {
	pi->torsoAnim = ( ( pi->torsoAnim & ANIM_TOGGLEBIT ) ^ ANIM_TOGGLEBIT ) | anim;

	if ( anim == TORSO_GESTURE ) {
		pi->torsoAnimationTimer = UI_TIMER_GESTURE;
	}

	if ( anim == TORSO_ATTACK || anim == TORSO_ATTACK2 ) {
		pi->torsoAnimationTimer = UI_TIMER_ATTACK;
	}
}


/*
===============
UI_SetTorsoAnim
===============
*/
static void UI_SetTorsoAnim( playerInfo_t *pi, int anim ) {
	if ( pi->pendingTorsoAnim ) {
		anim = pi->pendingTorsoAnim;
		pi->pendingTorsoAnim = 0;
	}

	UI_ForceTorsoAnim( pi, anim );
}


/*
===============
UI_TorsoSequencing
===============
*/
static void UI_TorsoSequencing( playerInfo_t *pi ) {
	int		currentAnim;

	currentAnim = pi->torsoAnim & ~ANIM_TOGGLEBIT;

	if ( pi->weapon != pi->currentWeapon ) {
		if ( currentAnim != TORSO_DROP ) {
			pi->torsoAnimationTimer = UI_TIMER_WEAPON_SWITCH;
			UI_ForceTorsoAnim( pi, TORSO_DROP );
		}
	}

	if ( pi->torsoAnimationTimer > 0 ) {
		return;
	}

	if( currentAnim == TORSO_GESTURE ) {
		UI_SetTorsoAnim( pi, TORSO_STAND );
		return;
	}

	if( currentAnim == TORSO_ATTACK || currentAnim == TORSO_ATTACK2 ) {
		UI_SetTorsoAnim( pi, TORSO_STAND );
		return;
	}

	if ( currentAnim == TORSO_DROP ) {
		UI_PlayerInfo_SetWeapon( pi, pi->weapon );
		pi->torsoAnimationTimer = UI_TIMER_WEAPON_SWITCH;
		UI_ForceTorsoAnim( pi, TORSO_RAISE );
		return;
	}

	if ( currentAnim == TORSO_RAISE ) {
		UI_SetTorsoAnim( pi, TORSO_STAND );
		return;
	}
}


/*
===============
UI_LegsSequencing
===============
*/
static void UI_LegsSequencing( playerInfo_t *pi ) {
	int		currentAnim;

	currentAnim = pi->legsAnim & ~ANIM_TOGGLEBIT;

	if ( pi->legsAnimationTimer > 0 ) {
		if ( currentAnim == LEGS_JUMP ) {
			jumpHeight = JUMP_HEIGHT * sin( M_PI * ( UI_TIMER_JUMP - pi->legsAnimationTimer ) / UI_TIMER_JUMP );
		}
		return;
	}

	if ( currentAnim == LEGS_JUMP ) {
		UI_ForceLegsAnim( pi, LEGS_LAND );
		pi->legsAnimationTimer = UI_TIMER_LAND;
		jumpHeight = 0;
		return;
	}

	if ( currentAnim == LEGS_LAND ) {
		UI_SetLegsAnim( pi, LEGS_IDLE );
		return;
	}
}


/*
======================
UI_PositionEntityOnTag
======================
*/
static void UI_PositionEntityOnTag( refEntity_t *entity, const refEntity_t *parent, 
							clipHandle_t parentModel, char *tagName ) {
	int				i;
	orientation_t	lerped;
	
	// lerp the tag
	trap_CM_LerpTag( &lerped, parentModel, parent->oldframe, parent->frame,
		1.0 - parent->backlerp, tagName );

	// FIXME: allow origin offsets along tag?
	VectorCopy( parent->origin, entity->origin );
	for ( i = 0 ; i < 3 ; i++ ) {
		VectorMA( entity->origin, lerped.origin[i], parent->axis[i], entity->origin );
	}

	// cast away const because of compiler problems
	MatrixMultiply( lerped.axis, ((refEntity_t*)parent)->axis, entity->axis );
	entity->backlerp = parent->backlerp;
}


/*
======================
UI_RobotWeaponBarrel

WALKER 29.11.2026: the barrel block of a robot weapon (models/robotweapons/<id>_barrel,
make_robots.py); 0 for a weapon without one
======================
*/
qhandle_t UI_RobotWeaponBarrel( int weaponType ) {
	fileHandle_t	file;

	// not kept between calls: the handles change when the renderer restarts
	if ( weaponType < 0 || weaponType >= RWEAPON_COUNT ) {
		return 0;
	}
	if ( trap_FS_FOpenFile( va( "models/robotweapons/%s_barrel.glb", bg_robotWeapons[weaponType].id ), &file, FS_READ ) < 0 || !file ) {
		return 0;
	}
	trap_FS_FCloseFile( file );
	return trap_R_RegisterModel( va( "models/robotweapons/%s_barrel.md3", bg_robotWeapons[weaponType].id ) );
}


/*
======================
UI_PositionRotatedEntityOnTag
======================
*/
static void UI_PositionRotatedEntityOnTag( refEntity_t *entity, const refEntity_t *parent, 
							clipHandle_t parentModel, char *tagName ) {
	int				i;
	orientation_t	lerped;
	vec3_t			tempAxis[3];

	// lerp the tag
	trap_CM_LerpTag( &lerped, parentModel, parent->oldframe, parent->frame,
		1.0 - parent->backlerp, tagName );

	// FIXME: allow origin offsets along tag?
	VectorCopy( parent->origin, entity->origin );
	for ( i = 0 ; i < 3 ; i++ ) {
		VectorMA( entity->origin, lerped.origin[i], parent->axis[i], entity->origin );
	}

	// cast away const because of compiler problems
	MatrixMultiply( entity->axis, ((refEntity_t *)parent)->axis, tempAxis );
	MatrixMultiply( lerped.axis, tempAxis, entity->axis );
}


/*
===============
UI_SetLerpFrameAnimation
===============
*/
static void UI_SetLerpFrameAnimation( playerInfo_t *ci, lerpFrame_t *lf, int newAnimation ) {
	animation_t	*anim;

	lf->animationNumber = newAnimation;
	newAnimation &= ~ANIM_TOGGLEBIT;

	if ( newAnimation < 0 || newAnimation >= MAX_ANIMATIONS ) {
		trap_Error( va("Bad animation number: %i", newAnimation) );
	}

	anim = &ci->animations[ newAnimation ];

	lf->animation = anim;
	lf->animationTime = lf->frameTime + anim->initialLerp;
}


/*
===============
UI_RunLerpFrame
===============
*/
static void UI_RunLerpFrame( playerInfo_t *ci, lerpFrame_t *lf, int newAnimation ) {
	int			f;
	animation_t	*anim;

	// see if the animation sequence is switching
	if ( newAnimation != lf->animationNumber || !lf->animation ) {
		UI_SetLerpFrameAnimation( ci, lf, newAnimation );
	}

	// if we have passed the current frame, move it to
	// oldFrame and calculate a new frame
	if ( dp_realtime >= lf->frameTime ) {
		lf->oldFrame = lf->frame;
		lf->oldFrameTime = lf->frameTime;

		// get the next frame based on the animation
		anim = lf->animation;
		if ( dp_realtime < lf->animationTime ) {
			lf->frameTime = lf->animationTime;		// initial lerp
		} else {
			lf->frameTime = lf->oldFrameTime + anim->frameLerp;
		}
		f = ( lf->frameTime - lf->animationTime ) / anim->frameLerp;
		if ( f >= anim->numFrames ) {
			f -= anim->numFrames;
			if ( anim->loopFrames ) {
				f %= anim->loopFrames;
				f += anim->numFrames - anim->loopFrames;
			} else {
				f = anim->numFrames - 1;
				// the animation is stuck at the end, so it
				// can immediately transition to another sequence
				lf->frameTime = dp_realtime;
			}
		}
		lf->frame = anim->firstFrame + f;
		if ( dp_realtime > lf->frameTime ) {
			lf->frameTime = dp_realtime;
		}
	}

	if ( lf->frameTime > dp_realtime + 200 ) {
		lf->frameTime = dp_realtime;
	}

	if ( lf->oldFrameTime > dp_realtime ) {
		lf->oldFrameTime = dp_realtime;
	}
	// calculate current lerp value
	if ( lf->frameTime == lf->oldFrameTime ) {
		lf->backlerp = 0;
	} else {
		lf->backlerp = 1.0 - (float)( dp_realtime - lf->oldFrameTime ) / ( lf->frameTime - lf->oldFrameTime );
	}
}


/*
===============
UI_PlayerAnimation
===============
*/
static void UI_PlayerAnimation( playerInfo_t *pi, int *legsOld, int *legs, float *legsBackLerp,
						int *torsoOld, int *torso, float *torsoBackLerp ) {

	// legs animation
	pi->legsAnimationTimer -= uis.frametime;
	if ( pi->legsAnimationTimer < 0 ) {
		pi->legsAnimationTimer = 0;
	}

	UI_LegsSequencing( pi );

	if ( pi->legs.yawing && ( pi->legsAnim & ~ANIM_TOGGLEBIT ) == LEGS_IDLE ) {
		UI_RunLerpFrame( pi, &pi->legs, LEGS_TURN );
	} else {
		UI_RunLerpFrame( pi, &pi->legs, pi->legsAnim );
	}
	*legsOld = pi->legs.oldFrame;
	*legs = pi->legs.frame;
	*legsBackLerp = pi->legs.backlerp;

	// torso animation
	pi->torsoAnimationTimer -= uis.frametime;
	if ( pi->torsoAnimationTimer < 0 ) {
		pi->torsoAnimationTimer = 0;
	}

	UI_TorsoSequencing( pi );

	UI_RunLerpFrame( pi, &pi->torso, pi->torsoAnim );
	*torsoOld = pi->torso.oldFrame;
	*torso = pi->torso.frame;
	*torsoBackLerp = pi->torso.backlerp;
}


/*
==================
UI_SwingAngles
==================
*/
static void UI_SwingAngles( float destination, float swingTolerance, float clampTolerance,
					float speed, float *angle, qboolean *swinging ) {
	float	swing;
	float	move;
	float	scale;

	if ( !*swinging ) {
		// see if a swing should be started
		swing = AngleSubtract( *angle, destination );
		if ( swing > swingTolerance || swing < -swingTolerance ) {
			*swinging = qtrue;
		}
	}

	if ( !*swinging ) {
		return;
	}
	
	// modify the speed depending on the delta
	// so it doesn't seem so linear
	swing = AngleSubtract( destination, *angle );
	scale = fabs( swing );
	if ( scale < swingTolerance * 0.5 ) {
		scale = 0.5;
	} else if ( scale < swingTolerance ) {
		scale = 1.0;
	} else {
		scale = 2.0;
	}

	// swing towards the destination angle
	if ( swing >= 0 ) {
		move = uis.frametime * scale * speed;
		if ( move >= swing ) {
			move = swing;
			*swinging = qfalse;
		}
		*angle = AngleMod( *angle + move );
	} else if ( swing < 0 ) {
		move = uis.frametime * scale * -speed;
		if ( move <= swing ) {
			move = swing;
			*swinging = qfalse;
		}
		*angle = AngleMod( *angle + move );
	}

	// clamp to no more than tolerance
	swing = AngleSubtract( destination, *angle );
	if ( swing > clampTolerance ) {
		*angle = AngleMod( destination - (clampTolerance - 1) );
	} else if ( swing < -clampTolerance ) {
		*angle = AngleMod( destination + (clampTolerance - 1) );
	}
}


/*
======================
UI_MovedirAdjustment
======================
*/
static float UI_MovedirAdjustment( playerInfo_t *pi ) {
	vec3_t		relativeAngles;
	vec3_t		moveVector;

	VectorSubtract( pi->viewAngles, pi->moveAngles, relativeAngles );
	AngleVectors( relativeAngles, moveVector, NULL, NULL );
	if ( Q_fabs( moveVector[0] ) < 0.01 ) {
		moveVector[0] = 0.0;
	}
	if ( Q_fabs( moveVector[1] ) < 0.01 ) {
		moveVector[1] = 0.0;
	}

	if ( moveVector[1] == 0 && moveVector[0] > 0 ) {
		return 0;
	}
	if ( moveVector[1] < 0 && moveVector[0] > 0 ) {
		return 22;
	}
	if ( moveVector[1] < 0 && moveVector[0] == 0 ) {
		return 45;
	}
	if ( moveVector[1] < 0 && moveVector[0] < 0 ) {
		return -22;
	}
	if ( moveVector[1] == 0 && moveVector[0] < 0 ) {
		return 0;
	}
	if ( moveVector[1] > 0 && moveVector[0] < 0 ) {
		return 22;
	}
	if ( moveVector[1] > 0 && moveVector[0] == 0 ) {
		return  -45;
	}

	return -22;
}


/*
===============
UI_PlayerAngles
===============
*/
static void UI_PlayerAngles( playerInfo_t *pi, vec3_t legs[3], vec3_t torso[3], vec3_t head[3] ) {
	vec3_t		legsAngles, torsoAngles, headAngles;
	float		dest;
	float		adjust;

	VectorCopy( pi->viewAngles, headAngles );
	headAngles[YAW] = AngleMod( headAngles[YAW] );
	VectorClear( legsAngles );
	VectorClear( torsoAngles );

	// --------- yaw -------------

	// allow yaw to drift a bit
	if ( ( pi->legsAnim & ~ANIM_TOGGLEBIT ) != LEGS_IDLE 
		|| ( pi->torsoAnim & ~ANIM_TOGGLEBIT ) != TORSO_STAND  ) {
		// if not standing still, always point all in the same direction
		pi->torso.yawing = qtrue;	// always center
		pi->torso.pitching = qtrue;	// always center
		pi->legs.yawing = qtrue;	// always center
	}

	// adjust legs for movement dir
	adjust = UI_MovedirAdjustment( pi );
	legsAngles[YAW] = headAngles[YAW] + adjust;
	torsoAngles[YAW] = headAngles[YAW] + 0.25 * adjust;


	// torso
	UI_SwingAngles( torsoAngles[YAW], 25, 90, SWINGSPEED, &pi->torso.yawAngle, &pi->torso.yawing );
	UI_SwingAngles( legsAngles[YAW], 40, 90, SWINGSPEED, &pi->legs.yawAngle, &pi->legs.yawing );

	torsoAngles[YAW] = pi->torso.yawAngle;
	legsAngles[YAW] = pi->legs.yawAngle;

	// --------- pitch -------------

	// only show a fraction of the pitch angle in the torso
	if ( headAngles[PITCH] > 180 ) {
		dest = (-360 + headAngles[PITCH]) * 0.75;
	} else {
		dest = headAngles[PITCH] * 0.75;
	}
	UI_SwingAngles( dest, 15, 30, 0.1f, &pi->torso.pitchAngle, &pi->torso.pitching );
	torsoAngles[PITCH] = pi->torso.pitchAngle;

	// pull the angles back out of the hierarchial chain
	AnglesSubtract( headAngles, torsoAngles, headAngles );
	AnglesSubtract( torsoAngles, legsAngles, torsoAngles );
	AnglesToAxis( legsAngles, legs );
	AnglesToAxis( torsoAngles, torso );
	AnglesToAxis( headAngles, head );
}


/*
===============
UI_PlayerFloatSprite
===============
*/
static void UI_PlayerFloatSprite( playerInfo_t *pi, vec3_t origin, qhandle_t shader ) {
	refEntity_t		ent;

	memset( &ent, 0, sizeof( ent ) );
	VectorCopy( origin, ent.origin );
	ent.origin[2] += 48;
	ent.reType = RT_SPRITE;
	ent.customShader = shader;
	ent.radius = 10;
	ent.renderfx = 0;
	trap_R_AddRefEntityToScene( &ent );
}


/*
======================
UI_MachinegunSpinAngle
======================
*/
float	UI_MachinegunSpinAngle( playerInfo_t *pi ) {
	int		delta;
	float	angle;
	float	speed;
	int		torsoAnim;

	delta = dp_realtime - pi->barrelTime;
	if ( pi->barrelSpinning ) {
		angle = pi->barrelAngle + delta * SPIN_SPEED;
	} else {
		if ( delta > COAST_TIME ) {
			delta = COAST_TIME;
		}

		speed = 0.5 * ( SPIN_SPEED + (float)( COAST_TIME - delta ) / COAST_TIME );
		angle = pi->barrelAngle + delta * speed;
	}

	torsoAnim = pi->torsoAnim  & ~ANIM_TOGGLEBIT;
	if( torsoAnim == TORSO_ATTACK2 ) {
		torsoAnim = TORSO_ATTACK;
	}
	if ( pi->barrelSpinning == !(torsoAnim == TORSO_ATTACK) ) {
		pi->barrelTime = dp_realtime;
		pi->barrelAngle = AngleMod( angle );
		pi->barrelSpinning = !!(torsoAnim == TORSO_ATTACK);
	}

	return angle;
}


/*
===============
UI_PlayerModelExtent

WALKER: bounds of the whole model (legs, torso on tag_torso, head on tag_head)
instead of a fixed human-sized box, so wide robots are framed correctly
===============
*/
static void UI_PlayerModelExtent( playerInfo_t *pi, vec3_t mins, vec3_t maxs ) {
	vec3_t			partMins, partMaxs, offset;
	orientation_t	tag;
	int				axis;

	trap_R_ModelBounds( pi->legsModel, mins, maxs );
	if ( mins[2] >= maxs[2] ) {
		VectorSet( mins, -16, -16, -24 );
		VectorSet( maxs, 16, 16, 32 );
		return;
	}
	trap_CM_LerpTag( &tag, pi->legsModel, 0, 0, 1.0f, "tag_torso" );
	VectorCopy( tag.origin, offset );
	trap_R_ModelBounds( pi->torsoModel, partMins, partMaxs );
	for ( axis = 0; axis < 3; axis++ ) {
		if ( partMins[axis] + offset[axis] < mins[axis] ) mins[axis] = partMins[axis] + offset[axis];
		if ( partMaxs[axis] + offset[axis] > maxs[axis] ) maxs[axis] = partMaxs[axis] + offset[axis];
	}
	trap_CM_LerpTag( &tag, pi->torsoModel, 0, 0, 1.0f, "tag_head" );
	VectorAdd( offset, tag.origin, offset );
	trap_R_ModelBounds( pi->headModel, partMins, partMaxs );
	for ( axis = 0; axis < 3; axis++ ) {
		if ( partMins[axis] + offset[axis] < mins[axis] ) mins[axis] = partMins[axis] + offset[axis];
		if ( partMaxs[axis] + offset[axis] > maxs[axis] ) maxs[axis] = partMaxs[axis] + offset[axis];
	}
}

/*
===============
UI_DrawPlayer
===============
*/
qboolean	uiPlayerOrbit;
float		uiPlayerOrbitPitch;
float		uiPlayerOrbitRoll;
float		uiPlayerOrbitZoom = 1;
float		uiPlayerOrbitPanX, uiPlayerOrbitPanY;
qboolean	uiPlayerStill;
qboolean	uiPlayerStudioLight;
float		uiPlayerLightYaw = 40;
float		uiPlayerLightPitch = 50;

/*
===============
UI_StudioLight

WALKER: the hangar key light and the floor its shadow falls on. The light goes
in first (the renderer takes the first dynamic light as the key light with
RDF_STUDIOLIGHT); the floor is an invisible plane at the feet that only writes
depth: the shadow volumes stop on it and the hangar picture behind darkens.
===============
*/
static void UI_StudioLight( const vec3_t centre ) {
	vec3_t	position;
	float	yaw = DEG2RAD( uiPlayerLightYaw ), pitch = DEG2RAD( uiPlayerLightPitch );

	// the camera looks along +x, +y is to its left
	position[0] = centre[0] - 1000 * cos( pitch ) * cos( yaw );
	position[1] = centre[1] - 1000 * cos( pitch ) * sin( yaw );
	position[2] = centre[2] + 1000 * sin( pitch );
	trap_R_AddLightToScene( position, 1000, 1.0f, 0.96f, 0.9f );
}

static void UI_StudioFloor( const vec3_t centre, float floorHeight ) {
	static qhandle_t	floorShader;
	polyVert_t			corners[4];
	int					corner;

	if ( !floorShader ) {
		floorShader = trap_R_RegisterShaderNoMip( "hangarShadowFloor" );
	}
	memset( corners, 0, sizeof( corners ) );
	for ( corner = 0 ; corner < 4 ; corner++ ) {
		corners[corner].xyz[0] = centre[0] + ( corner == 0 || corner == 3 ? -1500 : 1500 );
		corners[corner].xyz[1] = centre[1] + ( corner < 2 ? -1500 : 1500 );
		corners[corner].xyz[2] = floorHeight;
		corners[corner].modulate[0] = corners[corner].modulate[1] = corners[corner].modulate[2] = corners[corner].modulate[3] = 255;
	}
	trap_R_AddPolyToScene( floorShader, 4, corners );
}

/*
===============
UI_ModelFieldOfView

WALKER 30.11.2026: the horizontal field of view of a model box from its width in the
virtual 640x480 screen. Quake III took it from the width in pixels (90 degrees per 640):
the same at 640x480, but the big hangar preview at 1600x1200 got 173 degrees - the model
was stretched into long planes and spikes (only above 1024x768). Now it does not depend on
the resolution; at most 100 degrees
===============
*/
static float UI_ModelFieldOfView( float virtualWidth ) {
	float	fov = virtualWidth / 640.0f * 90.0f;

	if ( fov > 100.0f ) {
		fov = 100.0f;
	} else if ( fov < 1.0f ) {
		fov = 1.0f;
	}
	return (int)fov;
}


/*
===============
UI_PanView

WALKER 30.11.2026: the hangar shift (Ctrl + left button, Ctrl + arrows): the camera moves
across the line of sight, so the robot, the floor and the light move together. The shift is
in half widths of the view at zoom 1 at the distance of the model; on the screen it grows
with the zoom (the hangar divides the mouse travel by the zoom)
===============
*/
static void UI_PanView( refdef_t *refdef, float distance, float baseFovX ) {
	float	halfWidth = distance * tan( DEG2RAD( baseFovX ) * 0.5f );

	refdef->vieworg[1] += uiPlayerOrbitPanX * halfWidth;		// the camera to the left: the model to the right
	refdef->vieworg[2] += uiPlayerOrbitPanY * halfWidth;
}


/*
===============
UI_ZoomView

WALKER 30.11.2026: the hangar zoom narrows the field of view, the camera stays where the
whole model fits. Before, the camera came closer: at x2 it stood almost at the model,
and the near parts grew out of proportion (the model "spread")
===============
*/
static void UI_ZoomView( refdef_t *refdef, float zoom ) {
	refdef->fov_x = RAD2DEG( 2 * atan2( tan( DEG2RAD( refdef->fov_x ) * 0.5f ), zoom ) );
	refdef->fov_y = RAD2DEG( 2 * atan2( tan( DEG2RAD( refdef->fov_y ) * 0.5f ), zoom ) );
}


/*
===============
UI_OrbitVector

WALKER: turns a vector by the hangar pitch and roll (pitch about the camera's
side axis, roll about the line of sight)
===============
*/
static void UI_OrbitVector( vec3_t rotation[3], const vec3_t in, vec3_t out ) {
	vec3_t	result;
	int		i;

	for ( i = 0; i < 3; i++ ) {
		result[i] = in[0] * rotation[0][i] + in[1] * rotation[1][i] + in[2] * rotation[2][i];
	}
	VectorCopy( result, out );
}

void UI_DrawPlayer( float x, float y, float w, float h, playerInfo_t *pi, int time ) {
	float			fovX;		// WALKER 30.11.2026: UI_ModelFieldOfView
	refdef_t		refdef;
	refEntity_t		legs;
	refEntity_t		torso;
	refEntity_t		head;
	refEntity_t		gun;
	refEntity_t		barrel;
	refEntity_t		flash;
	vec3_t			origin;
	int				renderfx;
	vec3_t			mins = {-16, -16, -24};
	vec3_t			maxs = {16, 16, 32};
	float			len;
	float			xx;

	if ( !pi->legsModel || !pi->torsoModel || !pi->headModel || !pi->animations[0].numFrames ) {
		return;
	}

	dp_realtime = time;

	if ( pi->pendingWeapon != -1 && dp_realtime > pi->weaponTimer ) {
		pi->weapon = pi->pendingWeapon;
		pi->lastWeapon = pi->pendingWeapon;
		pi->pendingWeapon = -1;
		pi->weaponTimer = 0;
		if( pi->currentWeapon != pi->weapon ) {
			trap_S_StartLocalSound( weaponChangeSound, CHAN_LOCAL );
		}
	}

	fovX = UI_ModelFieldOfView( w );
	UI_AdjustFrom640( &x, &y, &w, &h );

	y -= jumpHeight;

	memset( &refdef, 0, sizeof( refdef ) );
	memset( &legs, 0, sizeof(legs) );
	memset( &torso, 0, sizeof(torso) );
	memset( &head, 0, sizeof(head) );

	refdef.rdflags = RDF_NOWORLDMODEL;

	AxisClear( refdef.viewaxis );

	refdef.x = x;
	refdef.y = y;
	refdef.width = w;
	refdef.height = h;

	refdef.fov_x = fovX;
	xx = refdef.width / tan( refdef.fov_x / 360 * M_PI );
	refdef.fov_y = atan2( refdef.height, xx );
	refdef.fov_y *= ( 360 / M_PI );

	// WALKER: distance so the whole model (it turns, so use its widest horizontal
	// extent) fits the box both ways with a margin
	UI_PlayerModelExtent( pi, mins, maxs );
	{
		float	radius, height, alongX, alongY;
		int		axis;

		radius = 0;
		for ( axis = 0; axis < 2; axis++ ) {
			if ( fabs( mins[axis] ) > radius ) radius = fabs( mins[axis] );
			if ( fabs( maxs[axis] ) > radius ) radius = fabs( maxs[axis] );
		}
		height = maxs[2] - mins[2];
		if ( uiPlayerOrbit ) {
			// any side may face the camera: fit the bounding sphere both ways
			radius = sqrt( radius * radius + 0.25f * height * height );
			height = 2 * radius;
		}
		alongX = radius / ( 0.85f * tan( DEG2RAD(refdef.fov_x) * 0.5 ) );
		alongY = 0.5f * height / ( 0.85f * tan( DEG2RAD(refdef.fov_y) * 0.5 ) );
		len = alongX > alongY ? alongX : alongY;
		if ( uiPlayerOrbit && uiPlayerOrbitZoom > 0 ) {
			UI_ZoomView( &refdef, uiPlayerOrbitZoom );		// WALKER: hangar zoom (mouse wheel)
		}
	}
	origin[0] = len + 0.5f * ( maxs[0] - mins[0] );
	origin[1] = 0;
	origin[2] = -0.5 * ( mins[2] + maxs[2] );
	if ( uiPlayerOrbit ) {
		UI_PanView( &refdef, origin[0], fovX );		// WALKER 30.11.2026: the hangar shift
	}

	refdef.time = dp_realtime;

	trap_R_ClearScene();

	// WALKER: hangar key light first (the first dynamic light); the floor after the turn
	if ( uiPlayerStudioLight ) {
		vec3_t	centre;

		VectorSet( centre, origin[0], origin[1], 0 );
		refdef.rdflags |= RDF_STUDIOLIGHT;
		UI_StudioLight( centre );
	}

	// get the rotation information
	UI_PlayerAngles( pi, legs.axis, torso.axis, head.axis );

	// WALKER: hangar pitch and roll turn the legs (torso and head follow their
	// tags) around the model centre, which sits on the line of sight
	if ( uiPlayerOrbit ) {
		vec3_t	orbitAngles, rotation[3], centre, offset;
		int		i;

		VectorSet( orbitAngles, uiPlayerOrbitPitch, 0, uiPlayerOrbitRoll );
		AnglesToAxis( orbitAngles, rotation );
		for ( i = 0; i < 3; i++ ) {
			UI_OrbitVector( rotation, legs.axis[i], legs.axis[i] );
		}
		VectorSet( centre, origin[0], origin[1], 0 );
		VectorSubtract( origin, centre, offset );
		UI_OrbitVector( rotation, offset, offset );
		VectorAdd( centre, offset, origin );
	}

	// WALKER 30.11.2026: the floor under the lowest corner of the turned model bounds. It was
	// at the feet of the upright model: a tilted model went under it, and the invisible floor
	// (it writes depth) cut away everything below it
	if ( uiPlayerStudioLight ) {
		vec3_t	centre;
		float	lowest = origin[2] + mins[2];
		int		corner;

		if ( uiPlayerOrbit ) {
			for ( corner = 0; corner < 8; corner++ ) {
				float	height = origin[2]
					+ ( ( corner & 1 ) ? maxs[0] : mins[0] ) * legs.axis[0][2]
					+ ( ( corner & 2 ) ? maxs[1] : mins[1] ) * legs.axis[1][2]
					+ ( ( corner & 4 ) ? maxs[2] : mins[2] ) * legs.axis[2][2];
				if ( height < lowest ) {
					lowest = height;
				}
			}
		}
		VectorSet( centre, origin[0], origin[1], 0 );
		UI_StudioFloor( centre, lowest );
	}
	
	// get the animation state (after rotation, to allow feet shuffle)
	UI_PlayerAnimation( pi, &legs.oldframe, &legs.frame, &legs.backlerp,
		 &torso.oldframe, &torso.frame, &torso.backlerp );
	if ( uiPlayerStill ) {
		// WALKER 30.11.2026: the hangar shows the robot standing still: the idle animation
		// swayed it, and its legs moved while the robot was being looked at
		if ( pi->legs.animation ) {
			legs.frame = legs.oldframe = pi->legs.animation->firstFrame;
		}
		if ( pi->torso.animation ) {
			torso.frame = torso.oldframe = pi->torso.animation->firstFrame;
		}
		legs.backlerp = torso.backlerp = 0;
	}

	renderfx = RF_LIGHTING_ORIGIN | ( uiPlayerStudioLight ? 0 : RF_NOSHADOW );

	//
	// add the legs
	//
	legs.hModel = pi->legsModel;
	legs.customSkin = pi->legsSkin;

	VectorCopy( origin, legs.origin );

	VectorCopy( origin, legs.lightingOrigin );
	legs.renderfx = renderfx;
	VectorCopy (legs.origin, legs.oldorigin);
	Vector4Copy( pi->paintColor, legs.shaderRGBA );		// WALKER 01.12.2026: the COLOR paint

	trap_R_AddRefEntityToScene( &legs );

	if (!legs.hModel) {
		return;
	}

	//
	// add the torso
	//
	torso.hModel = pi->torsoModel;
	if (!torso.hModel) {
		return;
	}

	torso.customSkin = pi->torsoSkin;

	VectorCopy( origin, torso.lightingOrigin );

	UI_PositionRotatedEntityOnTag( &torso, &legs, pi->legsModel, "tag_torso");

	torso.renderfx = renderfx;
	Vector4Copy( pi->paintColor, torso.shaderRGBA );

	trap_R_AddRefEntityToScene( &torso );

	//
	// add the head
	//
	head.hModel = pi->headModel;
	if (!head.hModel) {
		return;
	}
	head.customSkin = pi->headSkin;

	VectorCopy( origin, head.lightingOrigin );

	UI_PositionRotatedEntityOnTag( &head, &torso, pi->torsoModel, "tag_head");

	head.renderfx = renderfx;
	Vector4Copy( pi->paintColor, head.shaderRGBA );

	trap_R_AddRefEntityToScene( &head );

	//
	// add the gun
	//
	memset( &gun, 0, sizeof(gun) );
	if ( pi->currentWeapon != WP_NONE && pi->weaponModel ) {	// WALKER: the robot has no separate gun model
		gun.hModel = pi->weaponModel;
		VectorCopy( origin, gun.lightingOrigin );
		UI_PositionEntityOnTag( &gun, &torso, pi->torsoModel, "tag_weapon");
		gun.renderfx = renderfx;
		trap_R_AddRefEntityToScene( &gun );
	}

	// WALKER: the weapons in the slots of the robot
	{
		int		slot;

		for ( slot = 0; slot < ROBOT_MAX_SLOTS; slot++ ) {
			if ( !pi->slotModels[slot] ) {
				continue;
			}
			memset( &gun, 0, sizeof( gun ) );
			gun.hModel = pi->slotModels[slot];
			VectorCopy( origin, gun.lightingOrigin );
			UI_PositionEntityOnTag( &gun, &torso, pi->torsoModel, va( "tag_weapon%i", slot + 1 ) );
			gun.renderfx = renderfx;
			trap_R_AddRefEntityToScene( &gun );
			if ( pi->slotBarrels[slot] ) {		// WALKER 29.11.2026: the barrel block, standing still
				refEntity_t	barrelBlock;
				memset( &barrelBlock, 0, sizeof( barrelBlock ) );
				barrelBlock.hModel = pi->slotBarrels[slot];
				VectorCopy( origin, barrelBlock.lightingOrigin );
				UI_PositionEntityOnTag( &barrelBlock, &gun, gun.hModel, "tag_barrel" );
				barrelBlock.renderfx = renderfx;
				trap_R_AddRefEntityToScene( &barrelBlock );
			}
		}
		memset( &gun, 0, sizeof( gun ) );
	}

	//
	// add the spinning barrel
	//
	if ( ( pi->realWeapon == WP_MACHINEGUN || pi->realWeapon == WP_GAUNTLET || pi->realWeapon == WP_BFG ) && pi->barrelModel ) {
		vec3_t	angles;

		memset( &barrel, 0, sizeof(barrel) );
		VectorCopy( origin, barrel.lightingOrigin );
		barrel.renderfx = renderfx;

		barrel.hModel = pi->barrelModel;
		angles[YAW] = 0;
		angles[PITCH] = 0;
		angles[ROLL] = UI_MachinegunSpinAngle( pi );
		if( pi->realWeapon == WP_GAUNTLET || pi->realWeapon == WP_BFG ) {
			angles[PITCH] = angles[ROLL];
			angles[ROLL] = 0;
		}
		AnglesToAxis( angles, barrel.axis );

		UI_PositionRotatedEntityOnTag( &barrel, &gun, pi->weaponModel, "tag_barrel");

		trap_R_AddRefEntityToScene( &barrel );
	}

	//
	// add muzzle flash
	//
	if ( dp_realtime <= pi->muzzleFlashTime ) {
		if ( pi->flashModel ) {
			memset( &flash, 0, sizeof(flash) );
			flash.hModel = pi->flashModel;
			VectorCopy( origin, flash.lightingOrigin );
			UI_PositionEntityOnTag( &flash, &gun, pi->weaponModel, "tag_flash");
			flash.renderfx = renderfx;
			trap_R_AddRefEntityToScene( &flash );
		}

		// make a dlight for the flash
		if ( pi->flashDlightColor[0] || pi->flashDlightColor[1] || pi->flashDlightColor[2] ) {
			trap_R_AddLightToScene( flash.origin, 200 + (rand()&31), pi->flashDlightColor[0],
				pi->flashDlightColor[1], pi->flashDlightColor[2] );
		}
	}

	//
	// add the chat icon
	//
	if ( pi->chat ) {
		UI_PlayerFloatSprite( pi, origin, trap_R_RegisterShaderNoMip( "sprites/balloon3" ) );
	}

	if ( uiPlayerStudioLight ) {
		trap_R_RenderScene( &refdef );		// the key light only
		return;
	}

	//
	// add an accent light
	//
	origin[0] -= 100;	// + = behind, - = in front
	origin[1] += 100;	// + = left, - = right
	origin[2] += 100;	// + = above, - = below
	trap_R_AddLightToScene( origin, 500, 1.0, 1.0, 1.0 );

	origin[0] -= 100;
	origin[1] -= 100;
	origin[2] -= 100;
	trap_R_AddLightToScene( origin, 500, 1.0, 0.0, 0.0 );

	trap_R_RenderScene( &refdef );
}


/*
==========================
UI_RegisterClientSkin
==========================
*/
static qboolean UI_RegisterClientSkin( playerInfo_t *pi, const char *modelName, const char *skinName ) {
	char		filename[MAX_QPATH];

	Com_sprintf( filename, sizeof( filename ), "models/players/%s/lower_%s.skin", modelName, skinName );
	pi->legsSkin = trap_R_RegisterSkin( filename );

	Com_sprintf( filename, sizeof( filename ), "models/players/%s/upper_%s.skin", modelName, skinName );
	pi->torsoSkin = trap_R_RegisterSkin( filename );

	Com_sprintf( filename, sizeof( filename ), "models/players/%s/head_%s.skin", modelName, skinName );
	pi->headSkin = trap_R_RegisterSkin( filename );

	if ( !pi->legsSkin || !pi->torsoSkin || !pi->headSkin ) {
		return qfalse;
	}

	return qtrue;
}


/*
======================
UI_ParseAnimationFile
======================
*/
static qboolean UI_ParseAnimationFile( const char *filename, animation_t *animations ) {
	char		*text_p, *prev;
	int			len;
	int			i;
	char		*token;
	float		fps;
	int			skip;
	char		text[20000];
	fileHandle_t	f;

	memset( animations, 0, sizeof( animation_t ) * MAX_ANIMATIONS );

	// load the file
	len = trap_FS_FOpenFile( filename, &f, FS_READ );
	if ( len <= 0 ) {
		return qfalse;
	}
	if ( len >= ( sizeof( text ) - 1 ) ) {
		Com_Printf( "File %s too long\n", filename );
		return qfalse;
	}
	trap_FS_Read( text, len, f );
	text[len] = 0;
	trap_FS_FCloseFile( f );

	// parse the text
	text_p = text;
	skip = 0;	// quite the compiler warning

	// read optional parameters
	while ( 1 ) {
		prev = text_p;	// so we can unget
		token = COM_Parse( &text_p );
		if ( !token ) {
			break;
		}
		if ( !Q_stricmp( token, "footsteps" ) ) {
			token = COM_Parse( &text_p );
			if ( !token ) {
				break;
			}
			continue;
		} else if ( !Q_stricmp( token, "headoffset" ) ) {
			for ( i = 0 ; i < 3 ; i++ ) {
				token = COM_Parse( &text_p );
				if ( !token ) {
					break;
				}
			}
			continue;
		} else if ( !Q_stricmp( token, "sex" ) ) {
			token = COM_Parse( &text_p );
			if ( !token ) {
				break;
			}
			continue;
		}

		// if it is a number, start parsing animations
		if ( token[0] >= '0' && token[0] <= '9' ) {
			text_p = prev;	// unget the token
			break;
		}

		Com_Printf( "unknown token '%s' is %s\n", token, filename );
	}

	// read information for each frame
	for ( i = 0 ; i < MAX_ANIMATIONS ; i++ ) {

		token = COM_Parse( &text_p );
		if ( !token ) {
			break;
		}
		animations[i].firstFrame = atoi( token );
		// leg only frames are adjusted to not count the upper body only frames
		if ( i == LEGS_WALKCR ) {
			skip = animations[LEGS_WALKCR].firstFrame - animations[TORSO_GESTURE].firstFrame;
		}
		if ( i >= LEGS_WALKCR ) {
			animations[i].firstFrame -= skip;
		}

		token = COM_Parse( &text_p );
		if ( !token ) {
			break;
		}
		animations[i].numFrames = atoi( token );

		token = COM_Parse( &text_p );
		if ( !token ) {
			break;
		}
		animations[i].loopFrames = atoi( token );

		token = COM_Parse( &text_p );
		if ( !token ) {
			break;
		}
		fps = atof( token );
		if ( fps == 0 ) {
			fps = 1;
		}
		animations[i].frameLerp = 1000 / fps;
		animations[i].initialLerp = 1000 / fps;
	}

	if ( i != MAX_ANIMATIONS ) {
		Com_Printf( "Error parsing animation file: %s", filename );
		return qfalse;
	}

	return qtrue;
}


/*
==========================
UI_RegisterClientModelname
==========================
*/
qboolean UI_RegisterClientModelname( playerInfo_t *pi, const char *modelSkinName ) {
	char		modelName[MAX_QPATH];
	char		skinName[MAX_QPATH];
	char		filename[MAX_QPATH];
	char		*slash;

	pi->torsoModel = 0;
	pi->headModel = 0;

	if ( !modelSkinName[0] ) {
		return qfalse;
	}

	Q_strncpyz( modelName, modelSkinName, sizeof( modelName ) );

	slash = strchr( modelName, '/' );
	if ( !slash ) {
		// modelName did not include a skin name
		Q_strncpyz( skinName, "default", sizeof( skinName ) );
	} else {
		Q_strncpyz( skinName, slash + 1, sizeof( skinName ) );
		// truncate modelName
		*slash = 0;
	}

	// load cmodels before models so filecache works

	Com_sprintf( filename, sizeof( filename ), "models/players/%s/lower.md3", modelName );
	pi->legsModel = trap_R_RegisterModel( filename );
	if ( !pi->legsModel ) {
		Com_Printf( "Failed to load model file %s\n", filename );
		return qfalse;
	}

	Com_sprintf( filename, sizeof( filename ), "models/players/%s/upper.md3", modelName );
	pi->torsoModel = trap_R_RegisterModel( filename );
	if ( !pi->torsoModel ) {
		Com_Printf( "Failed to load model file %s\n", filename );
		return qfalse;
	}

	Com_sprintf( filename, sizeof( filename ), "models/players/%s/head.md3", modelName );
	pi->headModel = trap_R_RegisterModel( filename );
	if ( !pi->headModel ) {
		Com_Printf( "Failed to load model file %s\n", filename );
		return qfalse;
	}

	// if any skins failed to load, fall back to default
	if ( !UI_RegisterClientSkin( pi, modelName, skinName ) ) {
		if ( !UI_RegisterClientSkin( pi, modelName, "default" ) ) {
			Com_Printf( "Failed to load skin file: %s : %s\n", modelName, skinName );
			return qfalse;
		}
	}

	// load the animations
	Com_sprintf( filename, sizeof( filename ), "models/players/%s/animation.cfg", modelName );
	if ( !UI_ParseAnimationFile( filename, pi->animations ) ) {
		Com_Printf( "Failed to load animation file %s\n", filename );
		return qfalse;
	}

	return qtrue;
}


/*
=================
UI_PlayerInfo_SetPaintColor

WALKER 01.12.2026: the colour of the COLOR paint for the parts of the robot (the renderer
tints the grey paint of the "color" atlas by it); other paints - no colour. After
UI_PlayerInfo_SetModel (it clears the player)
=================
*/
void UI_PlayerInfo_SetPaintColor( playerInfo_t *pi, int paint, int color ) {
	pi->paintColor[0] = ( color >> 16 ) & 255;
	pi->paintColor[1] = ( color >> 8 ) & 255;
	pi->paintColor[2] = color & 255;
	pi->paintColor[3] = paint == ROBOT_PAINT_COLOR ? 255 : 0;
}


/*
===============
UI_PlayerInfo_SetModel
===============
*/
void UI_PlayerInfo_SetModel( playerInfo_t *pi, const char *model ) {
	memset( pi, 0, sizeof(*pi) );
	UI_RegisterClientModelname( pi, model );
	pi->weapon = WP_MACHINEGUN;
	pi->currentWeapon = pi->weapon;
	pi->lastWeapon = pi->weapon;
	pi->pendingWeapon = -1;
	pi->weaponTimer = 0;
	pi->chat = qfalse;
	pi->newModel = qtrue;
	UI_PlayerInfo_SetWeapon( pi, pi->weapon );
}


/*
===============
UI_PlayerInfo_SetInfo
===============
*/
void UI_PlayerInfo_SetInfo( playerInfo_t *pi, int legsAnim, int torsoAnim, vec3_t viewAngles, vec3_t moveAngles, weapon_t weaponNumber, qboolean chat ) {
	int			currentAnim;
	weapon_t	weaponNum;

	pi->chat = chat;

	// view angles
	VectorCopy( viewAngles, pi->viewAngles );

	// move angles
	VectorCopy( moveAngles, pi->moveAngles );

	if ( pi->newModel ) {
		pi->newModel = qfalse;

		jumpHeight = 0;
		pi->pendingLegsAnim = 0;
		UI_ForceLegsAnim( pi, legsAnim );
		pi->legs.yawAngle = viewAngles[YAW];
		pi->legs.yawing = qfalse;

		pi->pendingTorsoAnim = 0;
		UI_ForceTorsoAnim( pi, torsoAnim );
		pi->torso.yawAngle = viewAngles[YAW];
		pi->torso.yawing = qfalse;

		if ( weaponNumber != -1 ) {
			pi->weapon = weaponNumber;
			pi->currentWeapon = weaponNumber;
			pi->lastWeapon = weaponNumber;
			pi->pendingWeapon = -1;
			pi->weaponTimer = 0;
			UI_PlayerInfo_SetWeapon( pi, pi->weapon );
		}

		return;
	}

	// weapon
	if ( weaponNumber == -1 ) {
		pi->pendingWeapon = -1;
		pi->weaponTimer = 0;
	}
	else if ( weaponNumber != WP_NONE ) {
		pi->pendingWeapon = weaponNumber;
		pi->weaponTimer = dp_realtime + UI_TIMER_WEAPON_DELAY;
	}
	weaponNum = pi->lastWeapon;
	pi->weapon = weaponNum;

	if ( torsoAnim == BOTH_DEATH1 || legsAnim == BOTH_DEATH1 ) {
		torsoAnim = legsAnim = BOTH_DEATH1;
		pi->weapon = pi->currentWeapon = WP_NONE;
		UI_PlayerInfo_SetWeapon( pi, pi->weapon );

		jumpHeight = 0;
		pi->pendingLegsAnim = 0;
		UI_ForceLegsAnim( pi, legsAnim );

		pi->pendingTorsoAnim = 0;
		UI_ForceTorsoAnim( pi, torsoAnim );

		return;
	}

	// leg animation
	currentAnim = pi->legsAnim & ~ANIM_TOGGLEBIT;
	if ( legsAnim != LEGS_JUMP && ( currentAnim == LEGS_JUMP || currentAnim == LEGS_LAND ) ) {
		pi->pendingLegsAnim = legsAnim;
	}
	else if ( legsAnim != currentAnim ) {
		jumpHeight = 0;
		pi->pendingLegsAnim = 0;
		UI_ForceLegsAnim( pi, legsAnim );
	}

	// torso animation
	if ( torsoAnim == TORSO_STAND || torsoAnim == TORSO_STAND2 ) {
		if ( weaponNum == WP_NONE || weaponNum == WP_GAUNTLET ) {
			torsoAnim = TORSO_STAND2;
		}
		else {
			torsoAnim = TORSO_STAND;
		}
	}

	if ( torsoAnim == TORSO_ATTACK || torsoAnim == TORSO_ATTACK2 ) {
		if ( weaponNum == WP_NONE || weaponNum == WP_GAUNTLET ) {
			torsoAnim = TORSO_ATTACK2;
		}
		else {
			torsoAnim = TORSO_ATTACK;
		}
		pi->muzzleFlashTime = dp_realtime + UI_TIMER_MUZZLE_FLASH;
		//FIXME play firing sound here
	}

	currentAnim = pi->torsoAnim & ~ANIM_TOGGLEBIT;

	if ( weaponNum != pi->currentWeapon || currentAnim == TORSO_RAISE || currentAnim == TORSO_DROP ) {
		pi->pendingTorsoAnim = torsoAnim;
	}
	else if ( ( currentAnim == TORSO_GESTURE || currentAnim == TORSO_ATTACK ) && ( torsoAnim != currentAnim ) ) {
		pi->pendingTorsoAnim = torsoAnim;
	}
	else if ( torsoAnim != currentAnim ) {
		pi->pendingTorsoAnim = 0;
		UI_ForceTorsoAnim( pi, torsoAnim );
	}
}


/*
===============
UI_DrawRobotWeapon

WALKER 30.11.2026: a robot weapon alone: in the hangar preview (VIEW WEAPON, under the
key light with its shadow on the floor below) and as the avatars of the weapon panel.
The gun model and its barrel block (tag_barrel; it turns slowly when time is not 0),
framed by their bounds, turned by angles (pitch, yaw, roll) round their centre,
zoom > 1 brings it closer
===============
*/
void UI_DrawRobotWeapon( float x, float y, float w, float h, qhandle_t gunModel, qhandle_t barrelModel, const vec3_t angles, float zoom, int time ) {
	refdef_t		refdef;
	refEntity_t		gun, barrel;
	orientation_t	tag;
	vec3_t			mins, maxs, barrelMins, barrelMaxs, centre, local, spinAngles, place;
	vec3_t			spin[3];
	float			radius, len, xx, fovX;
	int				i;

	if ( !gunModel ) {
		return;
	}
	fovX = UI_ModelFieldOfView( w );
	UI_AdjustFrom640( &x, &y, &w, &h );
	memset( &refdef, 0, sizeof( refdef ) );
	refdef.rdflags = RDF_NOWORLDMODEL;
	AxisClear( refdef.viewaxis );
	refdef.x = x;
	refdef.y = y;
	refdef.width = w;
	refdef.height = h;
	refdef.fov_x = fovX;
	xx = refdef.width / tan( refdef.fov_x / 360 * M_PI );
	refdef.fov_y = atan2( refdef.height, xx ) * ( 360 / M_PI );
	refdef.time = time;

	// the bounds of the gun with its barrel block on the tag
	trap_R_ModelBounds( gunModel, mins, maxs );
	memset( &tag, 0, sizeof( tag ) );
	AxisClear( tag.axis );
	if ( barrelModel ) {
		// the return value of the syscall is not to be trusted in the UI (the engine
		// gives 0); a missing tag leaves the cleared one: the block at the gun origin
		trap_CM_LerpTag( &tag, gunModel, 0, 0, 0, "tag_barrel" );
		trap_R_ModelBounds( barrelModel, barrelMins, barrelMaxs );
		VectorAdd( barrelMins, tag.origin, barrelMins );
		VectorAdd( barrelMaxs, tag.origin, barrelMaxs );
		AddPointToBounds( barrelMins, mins, maxs );
		AddPointToBounds( barrelMaxs, mins, maxs );
	}
	VectorAdd( mins, maxs, local );
	VectorScale( local, 0.5f, local );
	VectorSubtract( maxs, mins, place );
	radius = 0.5f * VectorLength( place );
	if ( radius < 1 ) {
		radius = 1;
	}
	// the bounding sphere (any side may face the camera) inside the narrower field of view
	len = radius / ( 0.95f * sin( DEG2RAD( refdef.fov_y < refdef.fov_x ? refdef.fov_y : refdef.fov_x ) * 0.5f ) );
	if ( zoom > 0 ) {
		UI_ZoomView( &refdef, zoom );
	}
	if ( uiPlayerOrbit ) {
		UI_PanView( &refdef, len, fovX );		// the hangar preview (not the avatars)
	}
	VectorSet( centre, len, 0, 0 );

	trap_R_ClearScene();
	if ( uiPlayerStudioLight ) {
		refdef.rdflags |= RDF_STUDIOLIGHT;
		UI_StudioLight( centre );
		UI_StudioFloor( centre, centre[2] - radius * 1.05f );
	} else {
		// the avatars: a lamp above the camera, on the left
		vec3_t	lamp;

		VectorSet( lamp, 0, len * 0.6f, len * 0.8f );
		trap_R_AddLightToScene( lamp, len * 3, 1.0f, 0.95f, 0.88f );
	}

	memset( &gun, 0, sizeof( gun ) );
	AnglesToAxis( angles, gun.axis );
	// the centre of the bounds on the line of sight
	VectorCopy( centre, gun.origin );
	for ( i = 0; i < 3; i++ ) {
		VectorMA( gun.origin, -local[i], gun.axis[i], gun.origin );
	}
	VectorCopy( gun.origin, gun.oldorigin );
	VectorCopy( centre, gun.lightingOrigin );
	gun.hModel = gunModel;
	gun.renderfx = RF_LIGHTING_ORIGIN | ( uiPlayerStudioLight ? 0 : RF_NOSHADOW );
	trap_R_AddRefEntityToScene( &gun );

	if ( barrelModel ) {
		vec3_t	tagAxis[3];

		memset( &barrel, 0, sizeof( barrel ) );
		VectorSet( spinAngles, 0, 0, AngleMod( time * 0.12f ) );		// a slow turn, to show the barrels
		AnglesToAxis( spinAngles, spin );
		MatrixMultiply( spin, tag.axis, tagAxis );
		MatrixMultiply( tagAxis, gun.axis, barrel.axis );
		VectorCopy( gun.origin, barrel.origin );
		for ( i = 0; i < 3; i++ ) {
			VectorMA( barrel.origin, tag.origin[i], gun.axis[i], barrel.origin );
		}
		VectorCopy( barrel.origin, barrel.oldorigin );
		VectorCopy( centre, barrel.lightingOrigin );
		barrel.hModel = barrelModel;
		barrel.renderfx = gun.renderfx;
		trap_R_AddRefEntityToScene( &barrel );
	}
	trap_R_RenderScene( &refdef );
}
