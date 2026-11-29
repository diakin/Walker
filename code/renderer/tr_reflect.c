/*
===========================================================================
WALKER (29.11.2026): what the robots reflect.

The material programs (tr_glsl.c) reflect the surroundings of a robot from one
picture of all directions around it: a latitude-longitude map (u - the azimuth,
atan2( y, x ), v - from the zenith down to the nadir), 1024 x 512 with mip levels;
a glossy surface takes the sharp level, a matte one a blurred level.

  the map of a level - its sky: the six pictures of the sky box of the sky shader
	(skyparms), read with the same face choice and coordinates as the sky is
	drawn (tr_sky.c); below the horizon the ground darkens it. A sky without a
	box (only a colour, a cloud layer) - a sky of colours: zenith, horizon,
	ground and the glow around the sun of the level;
  without a world (the hangar, the cards of the choice of the robot) - a studio:
	dark walls and floor, a big soft light above in front, a strip of light
	behind.

Built when a level is loaded (R_BuildSkyReflection from RE_LoadWorldMap) and at
the start of the renderer (the studio).

This file is part of WALKER, based on the Quake III Arena source code
(GPL v2, see COPYING.txt).
===========================================================================
*/
#include "tr_local.h"

#define REFLECT_WIDTH		1024
#define REFLECT_HEIGHT		512

static image_t	*skyReflection;
static image_t	*studioReflection;

typedef struct {
	byte	*pixels;
	int		width, height;
} skyFace_t;


/*
=================
R_ReflectDirection

the direction of a texel of the map
=================
*/
static void R_ReflectDirection( int column, int row, vec3_t direction ) {
	float	azimuth = ( ( column + 0.5f ) / REFLECT_WIDTH - 0.5f ) * 2.0f * M_PI;
	float	polar = ( row + 0.5f ) / REFLECT_HEIGHT * M_PI;

	direction[0] = sin( polar ) * cos( azimuth );
	direction[1] = sin( polar ) * sin( azimuth );
	direction[2] = cos( polar );
}


/*
=================
R_SampleSkyBox

the colour of the sky box in a direction, 0..1 (tr_sky.c: the face by the
largest component, s and t by vec_to_st, the picture by sky_texorder)
=================
*/
static void R_SampleSkyBox( skyFace_t *faces, const vec3_t direction, vec3_t color ) {
	static const int	vecToSt[6][3] = { {-2,3,1}, {2,3,-1}, {1,3,2}, {-1,3,-2}, {-2,-1,3}, {-2,1,-3} };
	static const int	texOrder[6] = { 0, 2, 1, 3, 4, 5 };
	float				absolute[3], along, coordS, coordT, column, row, fracColumn, fracRow;
	int					axis, index, column0, row0, column1, row1, channel;
	skyFace_t			*face;

	for ( index = 0; index < 3; index++ ) {
		absolute[index] = fabs( direction[index] );
	}
	if ( absolute[0] > absolute[1] && absolute[0] > absolute[2] ) {
		axis = direction[0] < 0 ? 1 : 0;
	} else if ( absolute[1] > absolute[2] && absolute[1] > absolute[0] ) {
		axis = direction[1] < 0 ? 3 : 2;
	} else {
		axis = direction[2] < 0 ? 5 : 4;
	}
	index = vecToSt[axis][2];
	along = index > 0 ? direction[index - 1] : -direction[-index - 1];
	index = vecToSt[axis][0];
	coordS = ( index < 0 ? -direction[-index - 1] : direction[index - 1] ) / along;
	index = vecToSt[axis][1];
	coordT = ( index < 0 ? -direction[-index - 1] : direction[index - 1] ) / along;

	face = &faces[texOrder[axis]];
	column = ( coordS + 1.0f ) * 0.5f * face->width - 0.5f;
	row = ( 1.0f - ( coordT + 1.0f ) * 0.5f ) * face->height - 0.5f;
	column0 = (int)floor( column );
	row0 = (int)floor( row );
	fracColumn = column - column0;
	fracRow = row - row0;
	column1 = column0 + 1;
	row1 = row0 + 1;
	column0 = column0 < 0 ? 0 : ( column0 >= face->width ? face->width - 1 : column0 );
	column1 = column1 < 0 ? 0 : ( column1 >= face->width ? face->width - 1 : column1 );
	row0 = row0 < 0 ? 0 : ( row0 >= face->height ? face->height - 1 : row0 );
	row1 = row1 < 0 ? 0 : ( row1 >= face->height ? face->height - 1 : row1 );
	for ( channel = 0; channel < 3; channel++ ) {
		float	top = face->pixels[( row0 * face->width + column0 ) * 4 + channel] * ( 1 - fracColumn )
					+ face->pixels[( row0 * face->width + column1 ) * 4 + channel] * fracColumn;
		float	bottom = face->pixels[( row1 * face->width + column0 ) * 4 + channel] * ( 1 - fracColumn )
					+ face->pixels[( row1 * face->width + column1 ) * 4 + channel] * fracColumn;
		color[channel] = ( top * ( 1 - fracRow ) + bottom * fracRow ) / 255.0f;
	}
}


/*
=================
R_SkyOfColours

a sky without a box: blue zenith, pale horizon, the glow of the sun
=================
*/
static void R_SkyOfColours( const vec3_t direction, vec3_t color ) {
	static const vec3_t	zenith = { 0.25f, 0.42f, 0.62f };
	static const vec3_t	horizon = { 0.74f, 0.78f, 0.78f };
	float				up = direction[2] > 0 ? pow( direction[2], 0.55f ) : 0;
	float				closeness;

	VectorScale( horizon, 1 - up, color );
	VectorMA( color, up, zenith, color );
	if ( VectorLength( tr.sunLight ) > 0 ) {
		closeness = DotProduct( direction, tr.sunDirection );
		closeness = closeness > 0 ? closeness : 0;
		closeness = pow( closeness, 40.0f ) * 0.5f + pow( closeness, 600.0f ) * 1.5f;
		color[0] += closeness * 1.0f;
		color[1] += closeness * 0.94f;
		color[2] += closeness * 0.80f;
	}
}


/*
=================
R_GroundUnder

below the horizon the ground: the sky picture there (if any) goes over into
dark earth within a few degrees
=================
*/
static void R_GroundUnder( const vec3_t direction, vec3_t color ) {
	static const vec3_t	ground = { 0.20f, 0.22f, 0.17f };
	float				depth;

	if ( direction[2] >= 0 ) {
		return;
	}
	depth = -direction[2] * 6.0f;
	depth = depth > 1 ? 1 : depth;
	color[0] += ( ground[0] - color[0] ) * depth;
	color[1] += ( ground[1] - color[1] ) * depth;
	color[2] += ( ground[2] - color[2] ) * depth;
}


/*
=================
R_StudioColour

the hangar: dark walls, darker floor, a big soft light above in front (+x is
towards the camera of the hangar), a strip of light behind and a faint one
round the walls
=================
*/
static void R_StudioColour( const vec3_t direction, vec3_t color ) {
	float	value = 0.24f;
	float	softbox, strip;

	if ( direction[2] < 0 ) {
		value = 0.10f + 0.12f * ( 1 + direction[2] );
	}
	// soft light above, leaning to the front
	softbox = direction[2] * 0.8f + direction[0] * 0.45f;
	if ( softbox > 0.6f ) {
		value += ( softbox - 0.6f ) / 0.4f * 2.2f;
	}
	// a strip behind, a little above the horizon
	strip = 1.0f - fabs( direction[2] - 0.25f ) * 7.0f;
	if ( strip > 0 && direction[0] < -0.2f ) {
		value += strip * 1.2f * ( -direction[0] - 0.2f ) / 0.8f;
	}
	// a faint ring round the walls
	strip = 1.0f - fabs( direction[2] - 0.05f ) * 10.0f;
	if ( strip > 0 ) {
		value += strip * 0.25f;
	}
	color[0] = value;
	color[1] = value * 1.01f;
	color[2] = value * 1.04f;
}


/*
=================
R_FillReflection

the map from a colour of a direction
=================
*/
static image_t *R_FillReflection( const char *name, void ( *colour )( const vec3_t, vec3_t, void * ), void *data ) {
	byte	*pixels = ri.Hunk_AllocateTempMemory( REFLECT_WIDTH * REFLECT_HEIGHT * 4 );
	int		row, column, channel;
	image_t	*image;

	for ( row = 0; row < REFLECT_HEIGHT; row++ ) {
		for ( column = 0; column < REFLECT_WIDTH; column++ ) {
			vec3_t	direction, color;
			byte	*pixel = pixels + ( row * REFLECT_WIDTH + column ) * 4;

			R_ReflectDirection( column, row, direction );
			colour( direction, color, data );
			for ( channel = 0; channel < 3; channel++ ) {
				float	value = color[channel] * 255.0f;
				pixel[channel] = value < 0 ? 0 : ( value > 255 ? 255 : (byte)value );
			}
			pixel[3] = 255;
		}
	}
	image = R_CreateImage( name, pixels, REFLECT_WIDTH, REFLECT_HEIGHT, qtrue, qfalse, GL_REPEAT );
	// the poles do not repeat
	GL_Bind( image );
	qglTexParameterf( GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP );
	ri.Hunk_FreeTempMemory( pixels );
	return image;
}

static void R_SkyBoxColour( const vec3_t direction, vec3_t color, void *data ) {
	R_SampleSkyBox( (skyFace_t *)data, direction, color );
	R_GroundUnder( direction, color );
}

static void R_SkyColoursColour( const vec3_t direction, vec3_t color, void *data ) {
	R_SkyOfColours( direction, color );
	R_GroundUnder( direction, color );
}

static void R_StudioColourData( const vec3_t direction, vec3_t color, void *data ) {
	R_StudioColour( direction, color );
}


/*
=================
R_BuildSkyReflection

after a level is loaded: the map of its sky (the first sky shader with a box,
else a sky of colours)
=================
*/
void R_BuildSkyReflection( void ) {
	skyFace_t	faces[6];
	shader_t	*sky = NULL;
	int			index;

	skyReflection = NULL;
	for ( index = 0; index < tr.numShaders; index++ ) {
		if ( tr.shaders[index]->isSky && tr.shaders[index]->sky.outerbox[0]
			&& tr.shaders[index]->sky.outerbox[0] != tr.defaultImage ) {
			sky = tr.shaders[index];
			break;
		}
	}
	if ( sky ) {
		qboolean	complete = qtrue;

		Com_Memset( faces, 0, sizeof( faces ) );
		for ( index = 0; index < 6; index++ ) {
			if ( !sky->sky.outerbox[index] || sky->sky.outerbox[index] == tr.defaultImage ) {
				complete = qfalse;
				break;
			}
			R_LoadImage( sky->sky.outerbox[index]->imgName, &faces[index].pixels, &faces[index].width, &faces[index].height );
			if ( !faces[index].pixels ) {
				complete = qfalse;
				break;
			}
		}
		if ( complete ) {
			skyReflection = R_FillReflection( "*skyreflection", R_SkyBoxColour, faces );
		}
		for ( index = 0; index < 6; index++ ) {
			if ( faces[index].pixels ) {
				ri.Free( faces[index].pixels );
			}
		}
	}
	if ( !skyReflection ) {
		skyReflection = R_FillReflection( "*skyreflection", R_SkyColoursColour, NULL );
	}
	ri.Printf( PRINT_DEVELOPER, "reflection: %s\n", sky && skyReflection ? sky->name : "sky of colours" );
}


/*
=================
R_BuildStudioReflection

at the start of the renderer (images are created again after every restart)
=================
*/
void R_BuildStudioReflection( void ) {
	studioReflection = R_FillReflection( "*studioreflection", R_StudioColourData, NULL );
	skyReflection = NULL;
}


/*
=================
R_ReflectionImage

what the robots of the scene being drawn reflect
=================
*/
image_t *R_ReflectionImage( void ) {
	if ( ( backEnd.refdef.rdflags & RDF_NOWORLDMODEL ) || !skyReflection ) {
		return studioReflection ? studioReflection : tr.whiteImage;
	}
	return skyReflection;
}
