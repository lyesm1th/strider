/* Native Windows GUI entry point; the Python runtime is private to Strider. */
#define UNICODE
#define _UNICODE
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <shellapi.h>
#include <strsafe.h>
#include <wchar.h>

static const wchar_t *APP_MUTEX = L"Local\\StriderLauncherV033";
static const wchar_t *SETUP_MUTEX = L"Local\\StriderSetupV033";
static void alert(const wchar_t *text) { MessageBoxW(NULL,text,L"Strider",MB_OK|MB_ICONERROR); }
static BOOL existing_window(void) {
    HWND w=FindWindowW(NULL,L"Strider Launcher");
    if(!w) return FALSE;
    ShowWindow(w,SW_RESTORE);SetForegroundWindow(w);return TRUE;
}
static int probe(const wchar_t *root) {
    wchar_t p[32768];
    if(FAILED(StringCchPrintfW(p,32768,L"%ls\\state\\launcher.lock",root)))return 3;
    HANDLE f=CreateFileW(p,GENERIC_READ|GENERIC_WRITE,FILE_SHARE_READ|FILE_SHARE_WRITE|FILE_SHARE_DELETE,NULL,OPEN_EXISTING,FILE_ATTRIBUTE_NORMAL,NULL);
    if(f==INVALID_HANDLE_VALUE){DWORD e=GetLastError();return (e==ERROR_FILE_NOT_FOUND||e==ERROR_PATH_NOT_FOUND)?0:3;}
    OVERLAPPED o={0};BOOL ok=LockFileEx(f,LOCKFILE_EXCLUSIVE_LOCK|LOCKFILE_FAIL_IMMEDIATELY,0,1,0,&o);
    if(ok)UnlockFileEx(f,0,1,0,&o);CloseHandle(f);return ok?0:2;
}
int WINAPI wWinMain(HINSTANCE h,HINSTANCE prev,PWSTR cmd,int show){
    int argc=0;wchar_t **argv=CommandLineToArgvW(GetCommandLineW(),&argc);
    if(!argv)return 1;
    if(argc==3&&wcscmp(argv[1],L"--probe")==0){int r=probe(argv[2]);LocalFree(argv);return r;}
    BOOL minimized=argc==2&&wcscmp(argv[1],L"--minimized")==0;
    LocalFree(argv);
    HANDLE setup=OpenMutexW(SYNCHRONIZE,FALSE,SETUP_MUTEX);
    if(setup){CloseHandle(setup);alert(L"Триває встановлення Strider. Закрийте інсталятор і повторіть запуск.");return 2;}
    if(existing_window())return 0;
    HANDLE mutex=CreateMutexW(NULL,FALSE,APP_MUTEX);
    if(!mutex){alert(L"Не вдалося підготувати запуск Strider.");return 1;}
    if(GetLastError()==ERROR_ALREADY_EXISTS){CloseHandle(mutex);existing_window();return 0;}
    wchar_t root[32768],runtime[32768],exe[32768],script[32768],args[32768];
    DWORD len=GetModuleFileNameW(NULL,root,32768);
    if(len==0||len>=32768){CloseHandle(mutex);return 1;}
    wchar_t *slash=wcsrchr(root,L'\\');if(!slash){CloseHandle(mutex);return 1;}*slash=0;
    if(FAILED(StringCchPrintfW(runtime,32768,L"%ls\\runtime",root))||
       FAILED(StringCchPrintfW(exe,32768,L"%ls\\pythonw.exe",runtime))||
       FAILED(StringCchPrintfW(script,32768,L"%ls\\launcher\\bootstrap.py",root))||
       FAILED(StringCchPrintfW(args,32768,L"\"%ls\" -s -B \"%ls\" --root \"%ls\"%ls",exe,script,root,minimized?L" --minimized":L""))){CloseHandle(mutex);return 1;}
    if(GetFileAttributesW(exe)==INVALID_FILE_ATTRIBUTES||GetFileAttributesW(script)==INVALID_FILE_ATTRIBUTES){alert(L"Відсутні файли Strider. Повторіть встановлення повним Strider-Setup.exe. Дані не видаляйте.");CloseHandle(mutex);return 3;}
    if(probe(root)!=0){existing_window();CloseHandle(mutex);return 0;}
    SetEnvironmentVariableW(L"PYTHONHOME",runtime);
    SetEnvironmentVariableW(L"PYTHONPATH",NULL);
    SetEnvironmentVariableW(L"PYTHONNOUSERSITE",L"1");
    SetEnvironmentVariableW(L"PYTHONDONTWRITEBYTECODE",L"1");
    SetEnvironmentVariableW(L"PYTHONUTF8",L"1");
    SetEnvironmentVariableW(L"STRIDER_BUNDLED",L"1");
    STARTUPINFOW si={sizeof(si)};PROCESS_INFORMATION pi={0};
    if(!CreateProcessW(exe,args,NULL,NULL,FALSE,CREATE_NO_WINDOW,NULL,root,&si,&pi)){alert(L"Не вдалося запустити вбудований runtime Strider. Повторіть встановлення.");CloseHandle(mutex);return 4;}
    CloseHandle(pi.hThread);WaitForSingleObject(pi.hProcess,INFINITE);CloseHandle(pi.hProcess);CloseHandle(mutex);return 0;
}
