{
  WALKER: the control panel of the servers (walker-panel.exe, 04.12.2026): see panelmain.pas.
  Built by walker/panel/build.sh (Free Pascal + LCL of Lazarus, Win64).

  This file is part of WALKER (GPL v2, see COPYING.txt).
}
program WalkerPanel;

{$mode objfpc}{$H+}

uses
  Interfaces, Forms, PanelMain;

{$R walkerpanel.res}

begin
  Application.Scaled := True;
  Application.Title := 'WALKER - панель управления серверами';
  Application.Initialize;
  Application.CreateForm(TPanelForm, PanelForm);
  Application.Run;
end.
