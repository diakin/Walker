{
  WALKER: the control panel of the servers (04.12.2026).

  The window walker-panel.exe lives in the folder of the account server (C:\WalkerServer):
  - the top: the account server (walker-server.exe) and the battle servers (Walker.exe
    +set dedicated 2) - their state, start and stop;
  - the bottom: the page of the statistics of the account server (/panel) in TIpHtmlPanel,
    the HTML component of Lazarus; reloaded every 20 seconds.

  The settings of the panel: walker-panel.cfg next to the program
    game_folder C:\Games\Walker            the folder of Walker.exe
    game <port> <map> <players> <bots> <mode> <skill> <name>
                                           a battle server (as many lines as servers):
                                           bots - the players kept with bots (bot_minplayers;
                                           0 - none), mode - ffa, tourney, team, beacons,
                                           skill - of the bots, 1..5

  A battle server is started with a random rcon_password and stopped by "rcon quit" (the
  server tells the master it is going); the account server is stopped by POST /panel/shutdown.
  A server that does not end in 5 seconds is ended by the system.

  This file is part of WALKER (GPL v2, see COPYING.txt).
}
unit PanelMain;

{$mode objfpc}{$H+}

interface

uses
  Classes, SysUtils, Forms, Controls, Graphics, StdCtrls, ExtCtrls, ComCtrls, Dialogs,
  FPHttpClient, IpHtml, IpHttpBroker, WinSock2, Windows, ShellApi;

type
  { TChildProcess: a program started without a window (CreateProcessW). TProcess of FPC
    3.2.2 was not used: under Wine its Execute did not return while the started program ran }
  TChildProcess = class
  private
    ProcessHandle: THandle;
  public
    destructor Destroy; override;
    function Start(const Executable, Folder, Arguments: string): Boolean;
    function Running: Boolean;
    procedure Terminate;
    procedure Release;         // the program goes on alone
  end;

  { TGameServer: a line of the settings and its process }
  TGameServer = class
    Port: Integer;
    MapName: string;
    MaxPlayers: Integer;
    BotPlayers: Integer;       // players kept with bots (a human joins - a bot leaves), 0 - none
    Mode: string;              // ffa, tourney, team, beacons
    BotSkill: Integer;         // 1..5
    Title: string;
    Process: TChildProcess;
    RconPassword: string;
    StopAsked: QWord;          // GetTickCount64 of the stop, 0 - none
    constructor Create;
    destructor Destroy; override;
    function Running: Boolean;
  end;

  { TPanelProvider: the HTTP provider of IPro with short time-outs }
  TPanelProvider = class(TIpHttpDataProvider)
  public
    constructor Create(AOwner: TComponent); override;
  end;

  { TPanelForm }
  TPanelForm = class(TForm)
  private
    FolderPath: string;          // of the panel and of the account server
    SettingsPath: string;
    GameFolder: string;
    ServerAddress: string;       // 127.0.0.1:8080 from walker-server.cfg
    AccountProcess: TChildProcess;
    AccountStopAsked: QWord;
    AccountUp: Boolean;
    Games: TList;

    TopPanel: TPanel;
    AccountBox: TGroupBox;
    AccountState: TLabel;
    AccountStart, AccountStop, AccountLog, AccountSettings: TButton;
    GameBox: TGroupBox;
    GameList: TListView;
    GameStart, GameStop, GameAdd, GameEdit, GameRemove, GameFolderButton: TButton;
    GameFolderLabel: TLabel;
    Splitter: TSplitter;
    Html: TIpHtmlPanel;
    Provider: TPanelProvider;
    StateTimer, PageTimer, ScrollTimer: TTimer;
    PageScroll: Integer;         // the scroll position to restore after a reload
    ScrollTries: Integer;        // attempts left (the layout of the new page may not be ready)
    PageURL: string;             // of the page shown (a link of the page changes the period)
    PageLoaded: Boolean;         // a page of the server is shown (not the offline text)

    procedure BuildWindow;
    procedure LoadSettings;
    procedure SaveSettings;
    function ReadServerAddress: string;
    function HttpGet(const Path: string; Timeout: Integer; out Body: string): Integer;
    function HttpPost(const Path: string; Timeout: Integer): Integer;
    function PanelURL: string;
    procedure ShowOffline;
    procedure RefreshPage;
    procedure UpdateAccount;
    procedure UpdateGames;
    function SelectedGame: TGameServer;
    procedure StartAccount;
    procedure StopAccount;
    procedure StartGame(Game: TGameServer);
    procedure StopGame(Game: TGameServer);
    function EditGame(Game: TGameServer; const DialogCaption: string): Boolean;
    procedure OpenFile(const Path: string);

    procedure AccountStartClick(Sender: TObject);
    procedure AccountStopClick(Sender: TObject);
    procedure AccountLogClick(Sender: TObject);
    procedure AccountSettingsClick(Sender: TObject);
    procedure GameStartClick(Sender: TObject);
    procedure GameStopClick(Sender: TObject);
    procedure GameAddClick(Sender: TObject);
    procedure GameEditClick(Sender: TObject);
    procedure GameRemoveClick(Sender: TObject);
    procedure GameFolderClick(Sender: TObject);
    procedure StateTimerTick(Sender: TObject);
    procedure PageTimerTick(Sender: TObject);
    procedure ScrollTimerTick(Sender: TObject);
    procedure HtmlDocumentOpen(Sender: TObject);
    procedure FormCloseQuery(Sender: TObject; var CanClose: Boolean);
  public
    constructor Create(TheOwner: TComponent); override;
    constructor CreateNew(AOwner: TComponent; Num: Integer = 0); override;
    destructor Destroy; override;
  end;

var
  PanelForm: TPanelForm;

implementation

const
  ACCOUNT_EXE = 'walker-server.exe';
  GAME_EXE = 'Walker.exe';
  STOP_WAIT = 5000;            // ms before the system ends a server

{ TChildProcess }

destructor TChildProcess.Destroy;
begin
  Release;
  inherited Destroy;
end;

function TChildProcess.Start(const Executable, Folder, Arguments: string): Boolean;
var
  StartInfo: Windows.STARTUPINFOW;
  ProcessInfo: PROCESS_INFORMATION;
  CommandLine, Directory: UnicodeString;
begin
  Release;
  FillChar(StartInfo, SizeOf(StartInfo), 0);
  StartInfo.cb := SizeOf(StartInfo);
  StartInfo.dwFlags := STARTF_USESHOWWINDOW;
  StartInfo.wShowWindow := SW_HIDE;         // the console of the server and the window of a battle server
  CommandLine := UnicodeString(Trim('"' + Executable + '" ' + Arguments));
  Directory := UnicodeString(Folder);
  UniqueString(CommandLine);
  Result := CreateProcessW(nil, PWideChar(CommandLine), nil, nil, False, CREATE_UNICODE_ENVIRONMENT, nil,
    PWideChar(Directory), StartInfo, ProcessInfo);
  if Result then
  begin
    ProcessHandle := ProcessInfo.hProcess;
    CloseHandle(ProcessInfo.hThread);
  end;
end;

function TChildProcess.Running: Boolean;
var
  ExitCode: DWORD;
begin
  Result := (ProcessHandle <> 0) and GetExitCodeProcess(ProcessHandle, ExitCode) and (ExitCode = STILL_ACTIVE);
end;

procedure TChildProcess.Terminate;
begin
  if Running then
    TerminateProcess(ProcessHandle, 1);
end;

procedure TChildProcess.Release;
begin
  if ProcessHandle <> 0 then
    CloseHandle(ProcessHandle);
  ProcessHandle := 0;
end;

{ TGameServer }

// Create: a new server - beacons, 8 places, bots keep 6 players in the battle
constructor TGameServer.Create;
begin
  inherited Create;
  Port := 27961;
  MapName := 'wk_site';
  MaxPlayers := 8;
  BotPlayers := 6;
  Mode := 'beacons';
  BotSkill := 3;
  Title := 'WALKER';
end;

destructor TGameServer.Destroy;
begin
  Process.Free;
  inherited Destroy;
end;

function TGameServer.Running: Boolean;
begin
  Result := Assigned(Process) and Process.Running;
end;

{ TPanelProvider }

constructor TPanelProvider.Create(AOwner: TComponent);
begin
  inherited Create(AOwner);
  Client.ConnectTimeout := 1500;
  Client.IOTimeout := 3000;
end;

{ helpers }

function FormatSeconds(Seconds: Int64): string;
begin
  if Seconds >= 86400 then
    Result := Format('%d дн %d ч %d мин', [Seconds div 86400, Seconds mod 86400 div 3600, Seconds mod 3600 div 60])
  else if Seconds >= 3600 then
    Result := Format('%d ч %d мин', [Seconds div 3600, Seconds mod 3600 div 60])
  else
    Result := Format('%d мин %d с', [Seconds div 60, Seconds mod 60]);
end;

// JsonNumber: the number of "key": in a flat JSON answer (/health)
function JsonNumber(const Json, Key: string): Int64;
var
  Position, Finish: Integer;
begin
  Result := 0;
  Position := Pos('"' + Key + '":', Json);
  if Position = 0 then
    Exit;
  Position := Position + Length(Key) + 3;
  Finish := Position;
  while (Finish <= Length(Json)) and (Json[Finish] in ['0'..'9']) do
    Inc(Finish);
  Result := StrToInt64Def(Copy(Json, Position, Finish - Position), 0);
end;

// TitleAfterWords: the rest of a line after the first words ("game 27961 wk_site 8 WALKER 1")
function TitleAfterWords(const Line: string; Count: Integer): string;
var
  Rest: string;
  Index: Integer;
begin
  Rest := Trim(Line);
  for Index := 1 to Count do
  begin
    if Pos(' ', Rest) = 0 then
      Exit('');
    Rest := Trim(Copy(Rest, Pos(' ', Rest) + 1, MaxInt));
  end;
  Result := Rest;
end;

// ModeGametype: g_gametype of a mode of the panel (bg_public.h)
function ModeGametype(const Mode: string): Integer;
begin
  if Mode = 'tourney' then
    Result := 1
  else if Mode = 'team' then
    Result := 3
  else if Mode = 'beacons' then
    Result := 8
  else
    Result := 0;
end;

function ValidMode(const Mode: string): Boolean;
begin
  Result := (Mode = 'ffa') or (Mode = 'tourney') or (Mode = 'team') or (Mode = 'beacons');
end;

function RandomPassword: string;
const
  Letters = 'abcdefghijkmnopqrstuvwxyz23456789';
var
  Index: Integer;
begin
  Result := '';
  for Index := 1 to 16 do
    Result := Result + Letters[Random(Length(Letters)) + 1];
end;

// SendRcon: "rcon <password> <command>" to a battle server of this computer
procedure SendRcon(Port: Integer; const Password, Command: string);
var
  Data: WSAData;
  Sock: TSocket;
  Target: TSockAddrIn;
  Packet: AnsiString;
begin
  if WSAStartup($0202, Data) <> 0 then
    Exit;
  Sock := socket(AF_INET, SOCK_DGRAM, IPPROTO_UDP);
  if Sock <> INVALID_SOCKET then
  begin
    FillChar(Target, SizeOf(Target), 0);
    Target.sin_family := AF_INET;
    Target.sin_port := htons(Port);
    Target.sin_addr.S_addr := inet_addr('127.0.0.1');
    Packet := #255#255#255#255 + 'rcon ' + Password + ' ' + Command;
    sendto(Sock, PAnsiChar(Packet), Length(Packet), 0, @Target, SizeOf(Target));
    closesocket(Sock);
  end;
  WSACleanup;
end;

{ TPanelForm }

// Create: Application.CreateForm without a form file - the window is built in code
constructor TPanelForm.Create(TheOwner: TComponent);
begin
  CreateNew(TheOwner);
end;

constructor TPanelForm.CreateNew(AOwner: TComponent; Num: Integer);
begin
  inherited CreateNew(AOwner, Num);
  Randomize;
  FolderPath := ExtractFilePath(Application.ExeName);
  SettingsPath := FolderPath + 'walker-panel.cfg';
  Games := TList.Create;
  LoadSettings;
  ServerAddress := ReadServerAddress;
  BuildWindow;
  UpdateGames;
  UpdateAccount;
  RefreshPage;
end;

destructor TPanelForm.Destroy;
var
  Index: Integer;
begin
  for Index := 0 to Games.Count - 1 do
    TGameServer(Games[Index]).Free;
  Games.Free;
  AccountProcess.Free;
  inherited Destroy;
end;

procedure TPanelForm.BuildWindow;

  function MakeButton(AParent: TWinControl; const ACaption: string; ALeft, ATop, AWidth: Integer;
    AClick: TNotifyEvent): TButton;
  begin
    Result := TButton.Create(Self);
    Result.Parent := AParent;
    Result.Caption := ACaption;
    Result.SetBounds(ALeft, ATop, AWidth, 26);
    Result.OnClick := AClick;
  end;

  procedure AddColumn(const ACaption: string; AWidth: Integer);
  begin
    with GameList.Columns.Add do
    begin
      Caption := ACaption;
      Width := AWidth;
    end;
  end;

begin
  Caption := 'WALKER - панель управления серверами';
  Width := 1000;
  Height := 780;
  Position := poScreenCenter;
  OnCloseQuery := @FormCloseQuery;

  TopPanel := TPanel.Create(Self);
  TopPanel.Parent := Self;
  TopPanel.Align := alTop;
  TopPanel.Height := 250;
  TopPanel.BevelOuter := bvNone;

  // the account server
  AccountBox := TGroupBox.Create(Self);
  AccountBox.Parent := TopPanel;
  AccountBox.Align := alTop;
  AccountBox.Height := 64;
  AccountBox.Caption := ' Сервер аккаунтов (walker-server.exe) ';
  AccountState := TLabel.Create(Self);
  AccountState.Parent := AccountBox;
  AccountState.SetBounds(10, 10, 420, 20);
  AccountState.Font.Style := [fsBold];
  AccountStart := MakeButton(AccountBox, 'Запустить', 440, 6, 100, @AccountStartClick);
  AccountStop := MakeButton(AccountBox, 'Остановить', 546, 6, 100, @AccountStopClick);
  AccountLog := MakeButton(AccountBox, 'Журнал', 660, 6, 90, @AccountLogClick);
  AccountSettings := MakeButton(AccountBox, 'Настройки', 756, 6, 90, @AccountSettingsClick);

  // the battle servers
  GameBox := TGroupBox.Create(Self);
  GameBox.Parent := TopPanel;
  GameBox.Align := alClient;
  GameBox.Caption := ' Серверы боя (Walker.exe, выделенный сервер) ';
  GameList := TListView.Create(Self);
  GameList.Parent := GameBox;
  GameList.SetBounds(8, 4, 640, 128);
  GameList.ViewStyle := vsReport;
  GameList.ReadOnly := True;
  GameList.RowSelect := True;
  GameList.HideSelection := False;
  AddColumn('Название', 150);
  AddColumn('Порт', 50);
  AddColumn('Карта', 90);
  AddColumn('Режим', 70);
  AddColumn('Мест', 45);
  AddColumn('С ботами до', 80);
  AddColumn('Состояние', 140);
  GameStart := MakeButton(GameBox, 'Запустить', 660, 4, 100, @GameStartClick);
  GameStop := MakeButton(GameBox, 'Остановить', 766, 4, 100, @GameStopClick);
  GameAdd := MakeButton(GameBox, 'Добавить...', 660, 36, 100, @GameAddClick);
  GameEdit := MakeButton(GameBox, 'Изменить...', 766, 36, 100, @GameEditClick);
  GameRemove := MakeButton(GameBox, 'Удалить', 660, 68, 100, @GameRemoveClick);
  GameFolderButton := MakeButton(GameBox, 'Папка игры...', 766, 68, 100, @GameFolderClick);
  GameFolderLabel := TLabel.Create(Self);
  GameFolderLabel.Parent := GameBox;
  GameFolderLabel.SetBounds(8, 140, 860, 20);

  Splitter := TSplitter.Create(Self);
  Splitter.Parent := Self;
  Splitter.Align := alTop;
  Splitter.Top := TopPanel.Height + 1;

  // the page of the statistics
  Provider := TPanelProvider.Create(Self);
  Html := TIpHtmlPanel.Create(Self);
  Html.Parent := Self;
  Html.Align := alClient;
  Html.DataProvider := Provider;
  Html.OnDocumentOpen := @HtmlDocumentOpen;

  StateTimer := TTimer.Create(Self);
  StateTimer.Interval := 1000;
  StateTimer.OnTimer := @StateTimerTick;
  PageTimer := TTimer.Create(Self);
  PageTimer.Interval := 20000;
  PageTimer.OnTimer := @PageTimerTick;
  ScrollTimer := TTimer.Create(Self);
  ScrollTimer.Enabled := False;
  ScrollTimer.Interval := 40;
  ScrollTimer.OnTimer := @ScrollTimerTick;
end;

{ the settings }

procedure TPanelForm.LoadSettings;
var
  Lines, Words: TStringList;
  Index: Integer;
  Line: string;
  Game: TGameServer;
begin
  GameFolder := '';
  if not FileExists(SettingsPath) then
  begin
    Games.Add(TGameServer.Create);
    Exit;
  end;
  Lines := TStringList.Create;
  Words := TStringList.Create;
  try
    Lines.LoadFromFile(SettingsPath);
    for Index := 0 to Lines.Count - 1 do
    begin
      Line := Trim(Lines[Index]);
      if (Line = '') or (Line[1] = '#') then
        Continue;
      if Pos('game_folder ', Line) = 1 then
        GameFolder := Trim(Copy(Line, 13, MaxInt))
      else if Pos('game ', Line) = 1 then
      begin
        Words.Clear;
        ExtractStrings([' '], [], PChar(Line), Words);
        if Words.Count >= 4 then
        begin
          Game := TGameServer.Create;
          Game.Port := StrToIntDef(Words[1], 27961);
          Game.MapName := Words[2];
          Game.MaxPlayers := StrToIntDef(Words[3], 8);
          // since 04.12.2026: <bots> <mode> <skill> before the name; older lines: the name
          if (Words.Count >= 7) and ValidMode(Words[5]) then
          begin
            Game.BotPlayers := StrToIntDef(Words[4], Game.BotPlayers);
            Game.Mode := Words[5];
            Game.BotSkill := StrToIntDef(Words[6], Game.BotSkill);
            Game.Title := TitleAfterWords(Line, 7);
          end
          else
            Game.Title := TitleAfterWords(Line, 4);
          if Game.Title = '' then
            Game.Title := 'WALKER';
          Games.Add(Game);
        end;
      end;
    end;
  finally
    Words.Free;
    Lines.Free;
  end;
end;

procedure TPanelForm.SaveSettings;
var
  Lines: TStringList;
  Index: Integer;
  Game: TGameServer;
begin
  Lines := TStringList.Create;
  try
    Lines.Add('# WALKER: the settings of the control panel (walker-panel.exe)');
    Lines.Add('# game_folder - the folder of Walker.exe');
    Lines.Add('# game <port> <map> <players> <bots> <mode> <skill> <name> - a battle server (Walker.exe +set dedicated 2):');
    Lines.Add('#   bots - players kept with bots (0 - none), mode - ffa, tourney, team, beacons, skill - 1..5');
    Lines.Add('game_folder ' + GameFolder);
    for Index := 0 to Games.Count - 1 do
    begin
      Game := TGameServer(Games[Index]);
      Lines.Add(Format('game %d %s %d %d %s %d %s', [Game.Port, Game.MapName, Game.MaxPlayers, Game.BotPlayers,
        Game.Mode, Game.BotSkill, Game.Title]));
    end;
    Lines.SaveToFile(SettingsPath);
  finally
    Lines.Free;
  end;
end;

// ReadServerAddress: "listen" of walker-server.cfg; 0.0.0.0 - the panel asks 127.0.0.1
function TPanelForm.ReadServerAddress: string;
var
  Lines: TStringList;
  Index: Integer;
  Line: string;
begin
  Result := '127.0.0.1:8080';
  if not FileExists(FolderPath + 'walker-server.cfg') then
    Exit;
  Lines := TStringList.Create;
  try
    Lines.LoadFromFile(FolderPath + 'walker-server.cfg');
    for Index := 0 to Lines.Count - 1 do
    begin
      Line := Trim(Lines[Index]);
      if Pos('listen ', Line) = 1 then
        Result := Trim(Copy(Line, 8, MaxInt));
    end;
  finally
    Lines.Free;
  end;
  if (Pos('0.0.0.0:', Result) = 1) or (Pos(':', Result) = 1) then
    Result := '127.0.0.1:' + Copy(Result, Pos(':', Result) + 1, MaxInt);
end;

{ HTTP to the account server }

function TPanelForm.HttpGet(const Path: string; Timeout: Integer; out Body: string): Integer;
var
  Client: TFPHTTPClient;
begin
  Body := '';
  Client := TFPHTTPClient.Create(nil);
  try
    Client.ConnectTimeout := Timeout;
    Client.IOTimeout := Timeout;
    try
      Body := Client.Get('http://' + ServerAddress + Path);
          Result := Client.ResponseStatusCode;
    except
      Result := -1;
    end;
  finally
    Client.Free;
  end;
end;

function TPanelForm.HttpPost(const Path: string; Timeout: Integer): Integer;
var
  Client: TFPHTTPClient;
begin
  Client := TFPHTTPClient.Create(nil);
  try
    Client.ConnectTimeout := Timeout;
    Client.IOTimeout := Timeout;
    try
      Client.Post('http://' + ServerAddress + Path);
      Result := Client.ResponseStatusCode;
    except
      Result := -1;
    end;
  finally
    Client.Free;
  end;
end;

function TPanelForm.PanelURL: string;
begin
  Result := 'http://' + ServerAddress + '/panel';
end;

{ the page }

procedure TPanelForm.ShowOffline;
begin
  PageLoaded := False;
  Html.SetHtmlFromStr('<html><head><meta http-equiv="content-type" content="text/html; charset=utf-8"></head>' +
    '<body><font face="Arial" size="2"><br><b>Сервер аккаунтов не работает.</b><br><br>' +
    'Статистика появится здесь, когда он будет запущен (кнопка «Запустить» вверху).<br>' +
    'Адрес страницы: ' + PanelURL + '</font></body></html>');
end;

procedure TPanelForm.RefreshPage;
var
  Address: string;
begin
  if not AccountUp then
  begin
    ShowOffline;
    Exit;
  end;
  // the period the page shows now (a link of the page changes it), the scroll position
  Address := PageURL;
  if Pos('http://' + ServerAddress + '/panel', Address) <> 1 then
    Address := PanelURL;
  PageScroll := 0;
  if PageLoaded then
    try
      PageScroll := Html.VScrollPos;
    except
      PageScroll := 0;
    end;
  try
    Html.OpenURL(Address);
  except
    ShowOffline;
  end;
end;

procedure TPanelForm.HtmlDocumentOpen(Sender: TObject);
begin
  try
    if Pos('http://', Html.CurURL) = 1 then
    begin
      PageURL := Html.CurURL;
      PageLoaded := True;
    end;
    // OpenURL builds a new frame scrolled to the top; its scroll range appears only after the
    // layout, so the position is set again a little later (ScrollTimerTick)
    if PageLoaded and (PageScroll > 0) then
    begin
      Html.VScrollPos := PageScroll;
      ScrollTries := 10;
      ScrollTimer.Enabled := True;
    end;
  except
  end;
end;

procedure TPanelForm.ScrollTimerTick(Sender: TObject);
begin
  try
    Dec(ScrollTries);
    if PageLoaded and (Html.VScrollPos <> PageScroll) then
      Html.VScrollPos := PageScroll;
    if (ScrollTries <= 0) or not PageLoaded or (Html.VScrollPos = PageScroll) then
      ScrollTimer.Enabled := False;
  except
    ScrollTimer.Enabled := False;
  end;
end;

{ the state }

procedure TPanelForm.UpdateAccount;
var
  Body, StateText: string;
  WasUp, Ours: Boolean;
begin
  WasUp := AccountUp;
  AccountUp := HttpGet('/health', 800, Body) = 200;
  Ours := Assigned(AccountProcess) and AccountProcess.Running;
  if AccountUp then
  begin
    StateText := 'работает ' + FormatSeconds(JsonNumber(Body, 'uptime')) + ', пилотов в базе: ' +
      IntToStr(JsonNumber(Body, 'accounts'));
    if not Ours then
      StateText := StateText + ' (запущен не из панели)';
    AccountState.Font.Color := clGreen;
  end
  else if Ours then
  begin
    StateText := 'запускается...';
    AccountState.Font.Color := clOlive;
  end
  else
  begin
    StateText := 'остановлен';
    AccountState.Font.Color := clMaroon;
  end;
  AccountState.Caption := StateText + '   ' + ServerAddress;
  AccountStart.Enabled := not AccountUp and not Ours;
  AccountStop.Enabled := AccountUp or Ours;
  // a stop that did not finish in time: the system ends the process
  if (AccountStopAsked > 0) and Ours and (GetTickCount64 - AccountStopAsked > STOP_WAIT) then
  begin
    AccountProcess.Terminate;
    AccountStopAsked := 0;
  end;
  if not Ours then
    AccountStopAsked := 0;
  if WasUp <> AccountUp then
    RefreshPage;
end;

procedure TPanelForm.UpdateGames;
var
  Index, Selected: Integer;
  Game: TGameServer;
  Item: TListItem;
  State: string;
begin
  Selected := GameList.ItemIndex;
  GameList.Items.BeginUpdate;
  try
    while GameList.Items.Count > Games.Count do
      GameList.Items.Delete(GameList.Items.Count - 1);
    for Index := 0 to Games.Count - 1 do
    begin
      Game := TGameServer(Games[Index]);
      if Index < GameList.Items.Count then
        Item := GameList.Items[Index]
      else
      begin
        Item := GameList.Items.Add;
        Item.SubItems.Add('');
        Item.SubItems.Add('');
        Item.SubItems.Add('');
        Item.SubItems.Add('');
        Item.SubItems.Add('');
        Item.SubItems.Add('');
      end;
      if (Game.StopAsked > 0) and Game.Running and (GetTickCount64 - Game.StopAsked > STOP_WAIT) then
      begin
        Game.Process.Terminate;
        Game.StopAsked := 0;
      end;
      if Game.Running then
      begin
        if Game.StopAsked > 0 then
          State := 'останавливается...'
        else
          State := 'запущен из панели';
      end
      else
      begin
        Game.StopAsked := 0;
        State := 'остановлен';
      end;
      Item.Caption := Game.Title;
      Item.SubItems[0] := IntToStr(Game.Port);
      Item.SubItems[1] := Game.MapName;
      Item.SubItems[2] := Game.Mode;
      Item.SubItems[3] := IntToStr(Game.MaxPlayers);
      if Game.BotPlayers > 0 then
        Item.SubItems[4] := Format('%d (ур. %d)', [Game.BotPlayers, Game.BotSkill])
      else
        Item.SubItems[4] := 'без ботов';
      Item.SubItems[5] := State;
    end;
  finally
    GameList.Items.EndUpdate;
  end;
  if (Selected < 0) and (Games.Count > 0) then
    Selected := 0;
  if Selected < GameList.Items.Count then
    GameList.ItemIndex := Selected;
  if (GameFolder = '') or not FileExists(IncludeTrailingPathDelimiter(GameFolder) + GAME_EXE) then
  begin
    GameFolderLabel.Caption := 'Папка игры не указана или в ней нет Walker.exe: кнопка «Папка игры...»';
    GameFolderLabel.Font.Color := clMaroon;
  end
  else
  begin
    GameFolderLabel.Caption := 'Папка игры: ' + GameFolder;
    GameFolderLabel.Font.Color := clDefault;
  end;
end;

function TPanelForm.SelectedGame: TGameServer;
begin
  Result := nil;
  if (GameList.ItemIndex >= 0) and (GameList.ItemIndex < Games.Count) then
    Result := TGameServer(Games[GameList.ItemIndex]);
end;

{ start and stop }

procedure TPanelForm.StartAccount;
begin
  if not FileExists(FolderPath + ACCOUNT_EXE) then
  begin
    MessageDlg('Нет файла ' + FolderPath + ACCOUNT_EXE + #13#10 +
      'Панель должна лежать в папке сервера аккаунтов.', mtError, [mbOK], 0);
    Exit;
  end;
  if not Assigned(AccountProcess) then
    AccountProcess := TChildProcess.Create;
  // the console window of the server is hidden (SW_HIDE); the log: logs\walker-server.log
  if not AccountProcess.Start(FolderPath + ACCOUNT_EXE, ExcludeTrailingPathDelimiter(FolderPath), '') then
    MessageDlg('Сервер аккаунтов не запустился: ' + SysErrorMessage(GetLastError), mtError, [mbOK], 0);
  AccountStopAsked := 0;
end;

procedure TPanelForm.StopAccount;
begin
  // POST /panel/shutdown: the server ends by itself (also one started not from the panel)
  HttpPost('/panel/shutdown', 1500);
  AccountStopAsked := GetTickCount64;
end;

procedure TPanelForm.StartGame(Game: TGameServer);
var
  Executable: string;
  MinPlayers: Integer;
begin
  Executable := IncludeTrailingPathDelimiter(GameFolder) + GAME_EXE;
  if (GameFolder = '') or not FileExists(Executable) then
  begin
    MessageDlg('Укажите папку игры с Walker.exe (кнопка «Папка игры...»).', mtWarning, [mbOK], 0);
    Exit;
  end;
  if Game.Running then
    Exit;
  Game.RconPassword := RandomPassword;
  if not Assigned(Game.Process) then
    Game.Process := TChildProcess.Create;
  // dedicated 2: the server tells the master (the account server) about itself;
  // bot_minplayers: the game adds bots up to so many players and takes one away when a human
  // comes (g_bot.c, G_CheckMinimumPlayers); in the team modes the number is per team;
  // g_teamAutoJoin 1: a player goes into a team at once, not to the spectators (a spectator
  // does not count, the bot would stay)
  MinPlayers := Game.BotPlayers;
  if ModeGametype(Game.Mode) >= 3 then
    MinPlayers := (Game.BotPlayers + 1) div 2;
  if not Game.Process.Start(Executable, ExcludeTrailingPathDelimiter(GameFolder),
    Format('+set dedicated 2 +set net_port %d +set sv_hostname "%s" +set sv_maxclients %d +set rconpassword %s ' +
    '+set g_gametype %d +set bot_minplayers %d +set g_spSkill %d +set g_teamAutoJoin 1 +map %s',
    [Game.Port, StringReplace(Game.Title, '"', '', [rfReplaceAll]), Game.MaxPlayers, Game.RconPassword,
    ModeGametype(Game.Mode), MinPlayers, Game.BotSkill, Game.MapName])) then
    MessageDlg('Сервер боя не запустился: ' + SysErrorMessage(GetLastError), mtError, [mbOK], 0);
  Game.StopAsked := 0;
end;

procedure TPanelForm.StopGame(Game: TGameServer);
begin
  if not Game.Running then
    Exit;
  SendRcon(Game.Port, Game.RconPassword, 'quit');
  Game.StopAsked := GetTickCount64;
end;

function TPanelForm.EditGame(Game: TGameServer; const DialogCaption: string): Boolean;
var
  Values: array of string;
begin
  SetLength(Values, 7);
  Values[0] := Game.Title;
  Values[1] := IntToStr(Game.Port);
  Values[2] := Game.MapName;
  Values[3] := IntToStr(Game.MaxPlayers);
  Values[4] := Game.Mode;
  Values[5] := IntToStr(Game.BotPlayers);
  Values[6] := IntToStr(Game.BotSkill);
  Result := InputQuery(DialogCaption, ['Название', 'Порт UDP (27960-27963 видны в локальной сети)', 'Карта (wk_site, wk_islands...)',
    'Мест', 'Режим: beacons, team, ffa, tourney', 'Игроков вместе с ботами (0 - без ботов)', 'Уровень ботов (1-5)'], Values);
  if not Result then
    Exit;
  Game.Title := Trim(Values[0]);
  if Game.Title = '' then
    Game.Title := 'WALKER';
  Game.Port := StrToIntDef(Trim(Values[1]), Game.Port);
  if Trim(Values[2]) <> '' then
    Game.MapName := Trim(Values[2]);
  Game.MaxPlayers := StrToIntDef(Trim(Values[3]), Game.MaxPlayers);
  if ValidMode(LowerCase(Trim(Values[4]))) then
    Game.Mode := LowerCase(Trim(Values[4]));
  Game.BotPlayers := StrToIntDef(Trim(Values[5]), Game.BotPlayers);
  if Game.BotPlayers < 0 then
    Game.BotPlayers := 0;
  if Game.BotPlayers > Game.MaxPlayers then
    Game.BotPlayers := Game.MaxPlayers;
  Game.BotSkill := StrToIntDef(Trim(Values[6]), Game.BotSkill);
  if Game.BotSkill < 1 then
    Game.BotSkill := 1;
  if Game.BotSkill > 5 then
    Game.BotSkill := 5;
end;

procedure TPanelForm.OpenFile(const Path: string);
begin
  ShellExecute(0, 'open', 'notepad.exe', PChar('"' + Path + '"'), nil, SW_SHOWNORMAL);
end;

{ the buttons }

procedure TPanelForm.AccountStartClick(Sender: TObject);
begin
  StartAccount;
  UpdateAccount;
end;

procedure TPanelForm.AccountStopClick(Sender: TObject);
begin
  StopAccount;
  UpdateAccount;
end;

procedure TPanelForm.AccountLogClick(Sender: TObject);
begin
  OpenFile(FolderPath + 'logs\walker-server.log');
end;

procedure TPanelForm.AccountSettingsClick(Sender: TObject);
begin
  OpenFile(FolderPath + 'walker-server.cfg');
end;

procedure TPanelForm.GameStartClick(Sender: TObject);
begin
  if Assigned(SelectedGame) then
    StartGame(SelectedGame);
  UpdateGames;
end;

procedure TPanelForm.GameStopClick(Sender: TObject);
begin
  if Assigned(SelectedGame) then
    StopGame(SelectedGame);
  UpdateGames;
end;

procedure TPanelForm.GameAddClick(Sender: TObject);
var
  Game: TGameServer;
begin
  Game := TGameServer.Create;
  Game.Port := 27961 + Games.Count;
  Game.Title := 'WALKER ' + IntToStr(Games.Count + 1);
  if EditGame(Game, 'Новый сервер боя') then
  begin
    Games.Add(Game);
    SaveSettings;
    UpdateGames;
    GameList.ItemIndex := Games.Count - 1;
  end
  else
    Game.Free;
end;

procedure TPanelForm.GameEditClick(Sender: TObject);
begin
  if not Assigned(SelectedGame) then
    Exit;
  if SelectedGame.Running then
  begin
    MessageDlg('Сначала остановите сервер.', mtInformation, [mbOK], 0);
    Exit;
  end;
  if EditGame(SelectedGame, 'Сервер боя') then
  begin
    SaveSettings;
    UpdateGames;
  end;
end;

procedure TPanelForm.GameRemoveClick(Sender: TObject);
var
  Game: TGameServer;
begin
  Game := SelectedGame;
  if not Assigned(Game) then
    Exit;
  if Game.Running then
  begin
    MessageDlg('Сначала остановите сервер.', mtInformation, [mbOK], 0);
    Exit;
  end;
  if MessageDlg('Удалить сервер «' + Game.Title + '» из списка?', mtConfirmation, [mbYes, mbNo], 0) <> mrYes then
    Exit;
  Games.Remove(Game);
  Game.Free;
  SaveSettings;
  UpdateGames;
end;

procedure TPanelForm.GameFolderClick(Sender: TObject);
var
  Dialog: TSelectDirectoryDialog;
begin
  Dialog := TSelectDirectoryDialog.Create(Self);
  try
    Dialog.Title := 'Папка игры (в ней Walker.exe)';
    if GameFolder <> '' then
      Dialog.InitialDir := GameFolder;
    if Dialog.Execute then
    begin
      GameFolder := ExcludeTrailingPathDelimiter(Dialog.FileName);
      SaveSettings;
      UpdateGames;
    end;
  finally
    Dialog.Free;
  end;
end;

procedure TPanelForm.StateTimerTick(Sender: TObject);
begin
  try
    UpdateAccount;
    UpdateGames;
  except
    on E: Exception do
      AccountState.Caption := 'ошибка: ' + E.Message;
  end;
end;

procedure TPanelForm.PageTimerTick(Sender: TObject);
begin
  try
    if AccountUp then
      RefreshPage;
  except
    ShowOffline;
  end;
end;

procedure TPanelForm.FormCloseQuery(Sender: TObject; var CanClose: Boolean);
var
  Index: Integer;
  AnyRunning: Boolean;
  Answer: TModalResult;
begin
  AnyRunning := Assigned(AccountProcess) and AccountProcess.Running;
  for Index := 0 to Games.Count - 1 do
    AnyRunning := AnyRunning or TGameServer(Games[Index]).Running;
  if not AnyRunning then
    Exit;
  Answer := MessageDlg('Остановить серверы, запущенные из панели?' + #13#10 +
    '«Нет» - серверы продолжат работать без окна.', mtConfirmation, [mbYes, mbNo, mbCancel], 0);
  if Answer = mrCancel then
  begin
    CanClose := False;
    Exit;
  end;
  if Answer = mrYes then
  begin
    for Index := 0 to Games.Count - 1 do
      StopGame(TGameServer(Games[Index]));
    if Assigned(AccountProcess) and AccountProcess.Running then
      StopAccount;
    // up to 5 seconds for a clean end, then the system ends what is left
    for Index := 1 to 50 do
    begin
      Sleep(100);
      Application.ProcessMessages;
    end;
    for Index := 0 to Games.Count - 1 do
      if TGameServer(Games[Index]).Running then
        TGameServer(Games[Index]).Process.Terminate;
    if Assigned(AccountProcess) and AccountProcess.Running then
      AccountProcess.Terminate;
  end
  else
  begin
    // the processes stay: the panel does not end them when it frees its objects
    for Index := 0 to Games.Count - 1 do
      if Assigned(TGameServer(Games[Index]).Process) then
        TGameServer(Games[Index]).Process.Release;
    if Assigned(AccountProcess) then
      AccountProcess.Release;
  end;
end;

end.
