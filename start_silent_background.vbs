Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")
repoDir = fso.GetParentFolderName(WScript.ScriptFullName)
pywExe = repoDir & "\.venv\Scripts\pythonw.exe"
If Not fso.FileExists(pywExe) Then
    pywExe = repoDir & "\.venv\Scripts\python.exe"
End If
shell.CurrentDirectory = repoDir
cmd = """" & pywExe & """ -m uvicorn backend.main:app --host 127.0.0.1 --port 8000"
shell.Run cmd, 0, False
