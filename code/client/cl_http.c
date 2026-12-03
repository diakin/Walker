/*
===========================================================================
WALKER (03.12.2026): HTTP requests of the menu to the account server (walker/server).

The menu (QVM) does not reach the network: trap_HTTP_Request starts a request in a thread
of its own (connect, send, read until the server closes), trap_HTTP_Result gives the
answer when it is there. Plain HTTP/1.0 over WinSock: enough for the local server; HTTPS -
stage 7 (walker/docs/account_server_plan.md).

This file is part of WALKER (GPL v2, see COPYING.txt).
===========================================================================
*/

#include "client.h"

#ifdef _WIN32
#include <winsock.h>
#include <windows.h>
typedef SOCKET httpSocket_t;
#define HTTP_BAD_SOCKET		INVALID_SOCKET
#define HTTP_CloseSocket	closesocket
#else
#include <pthread.h>
#include <unistd.h>
#include <netdb.h>
#include <sys/socket.h>
#include <sys/time.h>
#include <netinet/in.h>
typedef int httpSocket_t;
#define HTTP_BAD_SOCKET		-1
#define HTTP_CloseSocket	close
#endif

#define HTTP_SLOTS			4
#define HTTP_MAX_ANSWER		65536		// the hangar in the .acc format is a few KB
#define HTTP_MAX_REQUEST	8192
#define HTTP_TIMEOUT_MS		15000

enum {
	SLOT_FREE,
	SLOT_RUNNING,		// the thread works with the slot
	SLOT_DONE			// the answer is there; the thread has left
};

typedef struct {
	volatile int	state;
	volatile int	abandoned;		// the menu was restarted: the thread frees the slot itself
	char			host[128];
	int				port;
	char			request[HTTP_MAX_REQUEST];
	int				requestLength;
	int				status;			// HTTP status, -1: no connection or no answer
	char			answer[HTTP_MAX_ANSWER];
	int				answerLength;
} httpSlot_t;

static httpSlot_t	httpSlots[HTTP_SLOTS];

/*
=================
HTTP_Finish

the last write of the thread: the answer is complete before the state says so
=================
*/
static void HTTP_Finish( httpSlot_t *slot ) {
#ifdef _WIN32
	if ( slot->abandoned ) {
		slot->abandoned = 0;
		InterlockedExchange( (LONG *)&slot->state, SLOT_FREE );
	} else {
		InterlockedExchange( (LONG *)&slot->state, SLOT_DONE );
	}
#else
	__sync_synchronize();
	slot->state = slot->abandoned ? SLOT_FREE : SLOT_DONE;
	slot->abandoned = 0;
#endif
}

/*
=================
HTTP_Work

the thread of one request; only the C library and sockets here, nothing of the engine
=================
*/
static void HTTP_Work( httpSlot_t *slot ) {
	struct hostent		*host;
	struct sockaddr_in	address;
	httpSocket_t		sock;
	int					sent, received, headerEnd, index;
	char				*body;
#ifdef _WIN32
	int					timeout = HTTP_TIMEOUT_MS;
#else
	struct timeval		timeout = { HTTP_TIMEOUT_MS / 1000, 0 };
#endif

	slot->status = -1;
	slot->answerLength = 0;
	slot->answer[0] = 0;

	host = gethostbyname( slot->host );
	if ( !host || host->h_addrtype != AF_INET ) {
		HTTP_Finish( slot );
		return;
	}
	memset( &address, 0, sizeof( address ) );
	address.sin_family = AF_INET;
	address.sin_port = htons( (unsigned short)slot->port );
	memcpy( &address.sin_addr, host->h_addr_list[0], sizeof( address.sin_addr ) );

	sock = socket( AF_INET, SOCK_STREAM, IPPROTO_TCP );
	if ( sock == HTTP_BAD_SOCKET ) {
		HTTP_Finish( slot );
		return;
	}
	setsockopt( sock, SOL_SOCKET, SO_RCVTIMEO, (const char *)&timeout, sizeof( timeout ) );
	setsockopt( sock, SOL_SOCKET, SO_SNDTIMEO, (const char *)&timeout, sizeof( timeout ) );
	if ( connect( sock, (struct sockaddr *)&address, sizeof( address ) ) != 0 ) {
		HTTP_CloseSocket( sock );
		HTTP_Finish( slot );
		return;
	}
	for ( sent = 0; sent < slot->requestLength; ) {
		int		count = send( sock, slot->request + sent, slot->requestLength - sent, 0 );
		if ( count <= 0 ) {
			HTTP_CloseSocket( sock );
			HTTP_Finish( slot );
			return;
		}
		sent += count;
	}
	// HTTP/1.0: the server closes the connection after the answer
	received = 0;
	while ( received < HTTP_MAX_ANSWER - 1 ) {
		int		count = recv( sock, slot->answer + received, HTTP_MAX_ANSWER - 1 - received, 0 );
		if ( count <= 0 ) {
			break;
		}
		received += count;
	}
	HTTP_CloseSocket( sock );
	slot->answer[received] = 0;

	// "HTTP/1.x 200 OK\r\n...\r\n\r\n<body>"
	headerEnd = -1;
	for ( index = 0; index + 3 < received; index++ ) {
		if ( slot->answer[index] == '\r' && slot->answer[index + 1] == '\n' &&
			slot->answer[index + 2] == '\r' && slot->answer[index + 3] == '\n' ) {
			headerEnd = index;
			break;
		}
	}
	if ( headerEnd < 0 || strncmp( slot->answer, "HTTP/", 5 ) ) {
		HTTP_Finish( slot );
		return;
	}
	for ( index = 5; index < headerEnd && slot->answer[index] != ' '; index++ ) {
	}
	slot->status = atoi( slot->answer + index );
	body = slot->answer + headerEnd + 4;
	slot->answerLength = received - ( headerEnd + 4 );
	memmove( slot->answer, body, slot->answerLength + 1 );
	HTTP_Finish( slot );
}

#ifdef _WIN32
static DWORD WINAPI HTTP_Thread( LPVOID parameter ) {
	HTTP_Work( (httpSlot_t *)parameter );
	return 0;
}
#else
static void *HTTP_Thread( void *parameter ) {
	HTTP_Work( (httpSlot_t *)parameter );
	return NULL;
}
#endif

/*
=================
HTTP_ParseUrl

"http://host[:port]/path" -> host, port, path; qfalse for anything else (https: stage 7)
=================
*/
static qboolean HTTP_ParseUrl( const char *url, char *host, int hostSize, int *port, char *path, int pathSize ) {
	const char	*cursor, *hostEnd, *pathStart;
	int			length;

	if ( Q_stricmpn( url, "http://", 7 ) ) {
		return qfalse;
	}
	cursor = url + 7;
	pathStart = strchr( cursor, '/' );
	if ( !pathStart ) {
		pathStart = cursor + strlen( cursor );
	}
	hostEnd = cursor;
	while ( hostEnd < pathStart && *hostEnd != ':' ) {
		hostEnd++;
	}
	length = hostEnd - cursor;
	if ( length <= 0 || length >= hostSize ) {
		return qfalse;
	}
	memcpy( host, cursor, length );
	host[length] = 0;
	*port = 80;
	if ( *hostEnd == ':' ) {
		*port = atoi( hostEnd + 1 );
		if ( *port <= 0 || *port > 65535 ) {
			return qfalse;
		}
	}
	Q_strncpyz( path, *pathStart ? pathStart : "/", pathSize );
	return qtrue;
}

/*
=================
CL_HTTP_Request

method "GET" or "POST", url "http://127.0.0.1:8080/auth/login", body (JSON) or "",
headers: extra lines ("Authorization: Bearer ...\r\n") or "". The number of the request,
-1: a wrong url, a too long request, all slots busy, no thread
=================
*/
int CL_HTTP_Request( const char *method, const char *url, const char *body, const char *headers ) {
	httpSlot_t	*slot;
	char		path[1024];
	int			index, bodyLength;
#ifdef _WIN32
	HANDLE		thread;
	DWORD		threadId;
#else
	pthread_t	thread;
#endif

	for ( index = 0; index < HTTP_SLOTS && httpSlots[index].state != SLOT_FREE; index++ ) {
	}
	if ( index == HTTP_SLOTS ) {
		Com_Printf( "HTTP: too many requests at once\n" );
		return -1;
	}
	slot = &httpSlots[index];
	if ( !HTTP_ParseUrl( url, slot->host, sizeof( slot->host ), &slot->port, path, sizeof( path ) ) ) {
		Com_Printf( "HTTP: not an http:// address: %s\n", url );
		return -1;
	}
	bodyLength = strlen( body );
	Com_sprintf( slot->request, sizeof( slot->request ),
		"%s %s HTTP/1.0\r\nHost: %s:%i\r\nUser-Agent: WALKER\r\nContent-Type: application/json\r\n"
		"Content-Length: %i\r\nConnection: close\r\n%s\r\n", method, path, slot->host, slot->port, bodyLength, headers );
	slot->requestLength = strlen( slot->request );
	if ( slot->requestLength + bodyLength >= (int)sizeof( slot->request ) - 1 ) {
		Com_Printf( "HTTP: the request is too long\n" );
		return -1;
	}
	memcpy( slot->request + slot->requestLength, body, bodyLength );
	slot->requestLength += bodyLength;
	slot->abandoned = 0;
	slot->state = SLOT_RUNNING;
#ifdef _WIN32
	{
		static qboolean	started;
		WSADATA			data;

		if ( !started ) {
			started = WSAStartup( MAKEWORD( 1, 1 ), &data ) == 0;		// counted: the engine has its own
		}
	}
	thread = CreateThread( NULL, 0, HTTP_Thread, slot, 0, &threadId );
	if ( !thread ) {
		slot->state = SLOT_FREE;
		return -1;
	}
	CloseHandle( thread );
#else
	if ( pthread_create( &thread, NULL, HTTP_Thread, slot ) ) {
		slot->state = SLOT_FREE;
		return -1;
	}
	pthread_detach( thread );
#endif
	return index;
}

/*
=================
CL_HTTP_Result

-2: still waiting; -3: no such request; -1: no connection or no answer; otherwise the
HTTP status, and the body goes into buffer (cut to size). The request is over then
=================
*/
int CL_HTTP_Result( int request, char *buffer, int size ) {
	httpSlot_t	*slot;
	int			status;

	if ( request < 0 || request >= HTTP_SLOTS ) {
		return -3;
	}
	slot = &httpSlots[request];
	if ( slot->state == SLOT_RUNNING ) {
		return -2;
	}
	if ( slot->state != SLOT_DONE ) {
		return -3;
	}
	if ( buffer && size > 0 ) {
		Q_strncpyz( buffer, slot->answer, size );
	}
	status = slot->status;
	slot->state = SLOT_FREE;
	return status;
}

/*
=================
CL_HTTP_Reset

the menu restarts: answers it will not take are dropped, running requests free their
slots when their threads finish
=================
*/
void CL_HTTP_Reset( void ) {
	int		index;

	for ( index = 0; index < HTTP_SLOTS; index++ ) {
		if ( httpSlots[index].state == SLOT_DONE ) {
			httpSlots[index].state = SLOT_FREE;
		} else if ( httpSlots[index].state == SLOT_RUNNING ) {
			httpSlots[index].abandoned = 1;
		}
	}
}
