# Build the offline Windows x64 package

The release ZIP contains the application, the official CPython 3.12.10 Windows x64 embeddable runtime, and Windows x64 dependencies. This build procedure requires Python 3.12 and network access to retrieve those build dependencies. The resulting app runs offline.

1. Download `python-3.12.10-embed-amd64.zip` from the [CPython 3.12.10 release](https://www.python.org/downloads/release/python-31210/). Extract its contents into `dist/Account Manager Command Center/runtime/`.
2. Download all binary wheels listed in `windows-x64.lock` into a separate directory. Use this command from the repo:

   ```sh
   python -m pip download --only-binary=:all: --no-deps --platform win_amd64 --python-version 3.12 --implementation cp --abi cp312 -r windows-x64.lock -d wheels
   ```

3. Install those wheels into the release directory:

   ```sh
   python -m pip install --no-index --find-links wheels --only-binary=:all: --no-deps --platform win_amd64 --python-version 3.12 --implementation cp --abi cp312 -r windows-x64.lock --target "dist/Account Manager Command Center/vendor"
   ```

4. Replace `runtime/python312._pth` with these four lines:

   ```text
   python312.zip
   .
   ..
   ../vendor
   ```

5. Copy `app.py`, `engine.py`, `exports.py`, `launch.py`, `standard_templates.py`, `requirements.txt`, `README.md`, and `static/` to the release root, next to `runtime/` and `vendor/`. Copy `launch-windows.cmd` there as `Launch Account Manager.cmd`. Exclude workspace data, Office templates supplied by users, and demo fixtures. Keep Python and dependency license files.
6. ZIP the release folder. Verify the ZIP integrity and SHA-256. On Windows x64, extract the ZIP, run `Launch Account Manager.cmd`, and confirm the empty workspace opens at `http://127.0.0.1:3000/`.

For source development, install `requirements.txt` in a Python 3.12 virtual environment and run `python launch.py`.
