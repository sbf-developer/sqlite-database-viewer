# Database Viewer

A Windows desktop app for browsing SQLite databases. It reads the database in read-only mode and displays the actual values and schema.

[Download Database Viewer for Windows (x64)](https://github.com/sbf-developer/sqlite-database-viewer/releases/latest/download/Database-Viewer-Windows-x64.exe)

![Database Viewer showing the people table in the Movies database](docs/database-viewer.png)

## Open the app

Run the downloaded Windows executable. It includes Python and SQLite. If you want to keep it on the taskbar, move the executable to a permanent folder first, then right-click its running taskbar icon and choose **Pin to taskbar**.

Choose **Open SQLite file** and pick a database such as `movies.db`. Select a table or view on the left. To open a file from the command line, pass its path after `viewer.py`.

- **Data** shows up to 200 rows per page. Double-click a cell to see the complete value and its SQLite storage type. Press Enter on a selected row to see all its values.
- **Structure** shows columns, declared types, primary keys, and foreign keys. Double-click a foreign key to open its referenced table.
- **Definition** shows the SQL stored in SQLite for the selected table or view.

This version opens SQLite database files. A `.sql` script is a separate file containing SQL commands. PostgreSQL uses a server connection and is outside this version.

## Run from source or build the Windows executable

Use Python 3.11 or newer with Tkinter and SQLite 3.37 or newer. Python for Windows includes these components with the default installation.

```powershell
python -B viewer.py
```

On Windows x64, install PyInstaller and run the build script. The executable is written to `dist/Database-Viewer-Windows-x64.exe`.

```powershell
python -m pip install PyInstaller==6.22.3
./build_windows.ps1
```
