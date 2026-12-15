PLUGIN_SLUG:="mzs_tools"

# load environment variables from .env.uv file for uv commands
export UV_ENV_FILE:=".env.uv"

# default recipe to display help information
default:
  @just --list

# create venv with uv on linux, automatically detecting system python version and qgis path
create-venv:
    #!/bin/bash
    set -euo pipefail

    # Detect system Python version
    PYTHON_VERSION=$(python3 -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')")
    echo "Detected system Python version: $PYTHON_VERSION"

    # Try to find QGIS Python libraries in common locations
    QGIS_PYTHON_LIB_PATH=""
    for path in "/usr/lib/python${PYTHON_VERSION}/site-packages" "/usr/share/qgis/python" "/usr/local/lib/python${PYTHON_VERSION}/site-packages"; do
        if [ -d "$path/qgis" ]; then
            QGIS_PYTHON_LIB_PATH="$path"
            echo "Found QGIS libraries at: $QGIS_PYTHON_LIB_PATH"
            break
        fi
    done

    if [ -z "$QGIS_PYTHON_LIB_PATH" ]; then
        echo "Warning: Could not find QGIS Python libraries. Using default path."
        QGIS_PYTHON_LIB_PATH="/usr/lib/python${PYTHON_VERSION}/site-packages"
    fi

    # Create virtual environment
    rm -rf .venv
    uv venv --system-site-packages --python "$PYTHON_VERSION"
    echo "$QGIS_PYTHON_LIB_PATH" > .venv/lib/python${PYTHON_VERSION}/site-packages/qgis.pth
    uv sync --all-groups
    uv run qgis-plugin-ci changelog latest

# create venv with manual python version and qgis path (for special cases)
create-venv-manual PYTHON_VERSION QGIS_PYTHON_LIB_PATH:
    rm -rf .venv
    uv venv --system-site-packages --python "{{ PYTHON_VERSION }}"
    echo "{{ QGIS_PYTHON_LIB_PATH }}" > .venv/lib/python{{ PYTHON_VERSION }}/site-packages/qgis.pth
    uv sync --all-groups
    uv run qgis-plugin-ci changelog latest

# create symbolic links for development
dev-link QGIS_PLUGIN_PATH="~/.local/share/QGIS/QGIS3/profiles/default/python/plugins" QGIS4_PLUGIN_PATH="~/.local/share/QGIS/QGIS4/profiles/default/python/plugins":
    #!/bin/bash
    set -euo pipefail
    # resolve the checkout from the justfile location (works for git worktrees too)
    REPO=$(pwd -P)

    # link_plugin <plugins dir>: (re)create a relative symlink to the plugin source in a QGIS profile plugins dir
    link_plugin() {
        local dir="${1/#\~/$HOME}"
        mkdir -p "$dir"
        dir=$(cd "$dir" && pwd -P)
        rm -rf "$dir/{{ PLUGIN_SLUG }}"
        ln -s "$(python3 -c 'import os, sys; print(os.path.relpath(sys.argv[1], sys.argv[2]))' "$REPO/{{ PLUGIN_SLUG }}" "$dir")" "$dir/{{ PLUGIN_SLUG }}"
        echo "Plugin symlink created at $dir/{{ PLUGIN_SLUG }}"
    }

    link_plugin "{{ QGIS_PLUGIN_PATH }}"
    link_plugin "{{ QGIS4_PLUGIN_PATH }}"

    # Create symlinks for supporting files (relative to the plugin directory, so they resolve in any checkout)
    ln -sfn ../LICENSE "$REPO/{{ PLUGIN_SLUG }}/LICENSE"
    ln -sfn ../CREDITS.md "$REPO/{{ PLUGIN_SLUG }}/CREDITS.md"
    ln -sfn ../CHANGELOG.md "$REPO/{{ PLUGIN_SLUG }}/CHANGELOG.md"

@bootstrap-dev: create-venv dev-link
    pre-commit install

@deps-update-check:
    uv sync --all-groups
    uv pip list --outdated

@deps-update:
    uv lock --upgrade

trans-update:
    uv run pylupdate5 ./{{ PLUGIN_SLUG }}/{{ PLUGIN_SLUG }}.pro

trans-compile:
    uv run lrelease ./{{ PLUGIN_SLUG }}/i18n/MzSTools_it.ts

docs-autobuild:
    uv sync --group docs
    uv run sphinx-autobuild -b html -c help/source help/source help/_build --port 8000

docs-build-html:
    uv sync --group docs
    uv run sphinx-build -b html -j auto -d help/_build/cache -q help/source help/_build/html

docs-build-pdf:
    #!/bin/bash
    set -e
    uv sync --group docs
    uv run sphinx-build -b latex -j auto -d help/_build/cache -q help/source help/_build/latex
    # Workaround for a Sphinx LaTeX probe that breaks when TeX Live's latex-dev tree is
    # installed: array-2024-06-01.sty is then visible, but the stable array.sty found
    # first declares no "v2.6" release, so "\RequirePackage{array}[=v2.6]" is a fatal
    # error. Replace the probe with the plain fallback.
    uv run python - <<'EOF'
    from pathlib import Path
    p = Path("help/_build/latex/sphinxlatextables.sty")
    lines = p.read_text().splitlines(keepends=True)
    out, i, patched = [], 0, False
    while i < len(lines):
        if lines[i].startswith("\\IfFileExists{array-2024-06-01.sty}"):
            out.append("\\RequirePackage{array}\n")
            patched = True
            i += 3  # probe line plus its two branch lines
        else:
            out.append(lines[i])
            i += 1
    if patched:
        p.write_text("".join(out))
    EOF
    pushd help/_build/latex
    latexmk -pdf -dvi- -ps- -interaction=nonstopmode -halt-on-error MzSTools.tex
    popd

# Type check the plugin code with pyright (basic mode, config in pyproject.toml); pyright is not a project dependency
typecheck *PYRIGHT_ARGS:
    uv run --with pyright pyright {{ PYRIGHT_ARGS }}

# Sync the testing dependency group from uv.lock
test-sync:
    uv sync --group testing

# Sync deps and run a quick check of the local QGIS test environment
test-check-env:
    uv sync --group testing
    uv run pytest -v tests/integration/test_qgis_env.py::test_qgis_environment

# Run all tests locally with pytest and coverage info, without GUI display
test TESTS_TO_RUN="tests": test-sync
    uv run pytest --cov={{ PLUGIN_SLUG }} --cov-report=term-missing --qgis_disable_gui --basetemp=.pytest_tmp -rs -v {{ TESTS_TO_RUN }}

# Run all tests locally with pytest and coverage info, with GUI display
test-gui TESTS_TO_RUN="tests" GUI_TIMEOUT="2": test-sync
    GUI_TIMEOUT={{ GUI_TIMEOUT }} uv run pytest --cov={{ PLUGIN_SLUG }} --cov-report=term-missing --basetemp=.pytest_tmp -rs -v {{ TESTS_TO_RUN }}

# Run the test suite in official QGIS Docker images: a matrix entry of the Tester workflow (e.g. "stable-resolute", "3.44-jammy") or "all".
# Extra arguments are passed to pytest, e.g. test paths: just test-docker 3.44-jammy tests/integration/test_polygon_cleaner.py
test-docker IMAGE="stable-resolute" *PYTEST_ARGS:
    #!/bin/bash
    set -uo pipefail
    if [ "{{ IMAGE }}" = "all" ]; then
        IMAGES=$(sed -n 's/^ *qgis-version: \[\(.*\)\].*/\1/p' .github/workflows/tester.yml | tr -d '"' | tr ',' ' ')
    else
        IMAGES="{{ IMAGE }}"
    fi
    FAILED=""
    for IMG in $IMAGES; do
        echo ">>> qgis/qgis:$IMG"
        docker pull "qgis/qgis:$IMG" && \
        docker run --rm -t --tmpfs /tmp:exec -v "$PWD":/tests_directory "qgis/qgis:$IMG" \
            bash /tests_directory/tests/run_docker_tests.sh {{ PYTEST_ARGS }} || FAILED="$FAILED $IMG"
    done
    if [ -n "$FAILED" ]; then
        echo "test-docker FAILED for:$FAILED"
        exit 1
    fi

WIN_COMPOSE := "docker compose -f docker/dockur-win11.yml"
WIN_SSH_KEY := "docker/.win11-ssh/id_ed25519"
WIN_SSH := "ssh -i " + WIN_SSH_KEY + " -p 2222 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR qgis@127.0.0.1"

# The first start installs Windows (from the ISO in WIN_ISO, if set, e.g. WIN_ISO=~/Win11_24H2_Italian_x64.iso just win-up),
# QGIS, a JRE and an OpenSSH server (C:\OEM\install.bat), about an hour: follow it on http://127.0.0.1:8006
# Start the Windows VM of docker/dockur-win11.yml
win-up:
    #!/bin/bash
    set -euo pipefail
    # SSH key of the VM, installed by docker/oem/install.bat
    if [ ! -f "{{ WIN_SSH_KEY }}" ]; then
        mkdir -p "$(dirname "{{ WIN_SSH_KEY }}")"
        ssh-keygen -q -t ed25519 -N "" -C mzs-tools-win11 -f "{{ WIN_SSH_KEY }}"
    fi
    cp "{{ WIN_SSH_KEY }}.pub" docker/oem/authorized_keys
    if [ -n "${WIN_ISO:-}" ]; then
        {{ WIN_COMPOSE }} -f docker/dockur-win11-iso.yml up -d
    else
        {{ WIN_COMPOSE }} up -d
    fi

# Stop the Windows VM
win-down:
    {{ WIN_COMPOSE }} down

# Open a shell (cmd.exe) in the Windows VM, or run a command: just win-ssh "type C:\OEM\install.log"
win-ssh *COMMAND:
    {{ WIN_SSH }} {{ if COMMAND == "" { "" } else { quote(COMMAND) } }}

# The working tree is copied to the VM. Extra arguments are passed to pytest, e.g.: just test-windows qgis tests/unit
# Run the test suite in the Windows VM (see win-up) with the OSGeo4W package "qgis-ltr", "qgis" (latest) or "all"
test-windows QGIS="qgis-ltr" *PYTEST_ARGS:
    #!/bin/bash
    set -uo pipefail
    SSH="{{ WIN_SSH }} -o BatchMode=yes -o ConnectTimeout=10"
    # SSH is available when the VM has booted; on the first start, after Windows and QGIS have been installed
    DEADLINE=$((SECONDS + ${WIN_WAIT_MINUTES:-120} * 60))
    until $SSH "exit 0" 2>/dev/null; do
        if [ $SECONDS -ge $DEADLINE ]; then
            echo "Windows VM not reachable with SSH: is it running (just win-up)? Installation log: C:\\OEM\\install.log"
            exit 1
        fi
        echo "waiting for the Windows VM..."
        sleep 30
    done

    # working tree (tracked and untracked files, not the ignored ones) and the locked testing dependencies
    TMP_DIR=$(mktemp -d)
    trap 'rm -rf "$TMP_DIR"' EXIT
    uv export --quiet --locked --only-group testing --no-hashes --no-emit-project --format requirements-txt \
        -o "$TMP_DIR/requirements-windows.txt" || exit 1
    git ls-files -z -co --exclude-standard > "$TMP_DIR/files"
    tar -cf - --ignore-failed-read --null -T "$TMP_DIR/files" -C "$TMP_DIR" requirements-windows.txt 2>/dev/null \
        | $SSH '(if exist C:\mzs-tools rmdir /s /q C:\mzs-tools) & mkdir C:\mzs-tools && tar -xf - -C C:/mzs-tools' \
        || { echo "copy of the working tree to the Windows VM failed"; exit 1; }

    if [ "{{ QGIS }}" = "all" ]; then PACKAGES="qgis-ltr qgis"; else PACKAGES="{{ QGIS }}"; fi
    FAILED=""
    for PACKAGE in $PACKAGES; do
        echo ">>> Windows, OSGeo4W $PACKAGE"
        $SSH "set QGIS_PACKAGE=$PACKAGE&& C:\mzs-tools\tests\run_windows_tests.bat {{ PYTEST_ARGS }}" || FAILED="$FAILED $PACKAGE"
    done
    if [ -n "$FAILED" ]; then
        echo "test-windows FAILED for:$FAILED"
        exit 1
    fi

# Run the GitHub "Tester" workflow locally with act, for one matrix entry (e.g. "stable-resolute", "3.44-noble") or "all"
test-act QGIS_VERSION="stable-resolute":
    #!/bin/bash
    # The workflow is run from a temporary copy with the workspace volume replaced by an absolute path (needed by act),
    # and the repo is copied to /tmp so that root-owned files created by the container don't end up in the working tree.
    set -uo pipefail
    WORKFLOW=".github/workflows/tester.yml"
    WORK_DIR=$(mktemp -d /tmp/mzs-tools-act.XXXXXX)
    SRC_DIR="$WORK_DIR/src"
    mkdir -p "$SRC_DIR"

    if [ "{{ QGIS_VERSION }}" = "all" ]; then
        VERSIONS=$(sed -n 's/^ *qgis-version: \[\(.*\)\].*/\1/p' "$WORKFLOW" | tr -d '"' | tr ',' ' ')
    else
        VERSIONS="{{ QGIS_VERSION }}"
    fi

    # files created by the containers are owned by root: remove them using docker
    cleanup() {
        docker run --rm -v /tmp:/t "qgis/qgis:${VERSIONS%% *}" rm -rf "/t/$(basename "$WORK_DIR")" >/dev/null 2>&1 || rm -rf "$WORK_DIR"
    }
    trap cleanup EXIT

    rsync -a --exclude .venv --exclude .git --exclude .pytest_tmp --exclude .pytest_cache \
        --exclude .qgis-settings --exclude __pycache__ ./ "$SRC_DIR/"
    sed -E "s|^(\s*- ).*github\.workspace.*:/home/root/mzs-tools|\1$SRC_DIR:/home/root/mzs-tools|" "$WORKFLOW" > "$WORK_DIR/tester.yml"

    FAILED=""
    for VERSION in $VERSIONS; do
        echo ">>> act: qgis/qgis:$VERSION"
        docker rm -f $(docker ps -aq --filter name=act--) >/dev/null 2>&1
        # act ignores "container.env" of the workflow, so the same variables are passed explicitly (keep in sync with tester.yml)
        act push -W "$WORK_DIR/tester.yml" -j test-all --matrix "qgis-version:$VERSION" \
            --env CI=true --env DISPLAY=:1 --env NO_MODALS=1 --env QT_QPA_PLATFORM=offscreen \
            --env PYTHONPATH=/usr/share/qgis/python/plugins:/usr/share/qgis/python:. || FAILED="$FAILED $VERSION"
    done
    docker rm -f $(docker ps -aq --filter name=act--) >/dev/null 2>&1

    if [ -n "$FAILED" ]; then
        echo "act run FAILED for:$FAILED"
        exit 1
    fi
    echo "act run succeeded for: $VERSIONS"

# Regenerate the "new" and reduced "imported" test projects for the current plugin version (run after a version bump)
test-data-current:
    uv sync --group testing
    uv run python tests/tools/build_test_data.py new
    uv run python tests/tools/build_test_data.py imported

@package VERSION:
    #!/bin/bash
    set -euo pipefail
    uv sync --group ci
    cp --remove-destination LICENSE {{ PLUGIN_SLUG }}/
    cp --remove-destination CHANGELOG.md {{ PLUGIN_SLUG }}/
    cp --remove-destination CREDITS.md {{ PLUGIN_SLUG }}/
    # LICENSE/CHANGELOG.md/CREDITS.md are git-ignored inside the plugin directory, so they are added to the zip as assets
    uv run qgis-plugin-ci package -c {{ VERSION }} \
        --asset-path {{ PLUGIN_SLUG }}/LICENSE \
        --asset-path {{ PLUGIN_SLUG }}/CHANGELOG.md \
        --asset-path {{ PLUGIN_SLUG }}/CREDITS.md

    # change the directory name in the zip file to MzSTools for compatibility with older versions of the plugin
    mkdir temp
    unzip {{ PLUGIN_SLUG }}.*.zip -d temp
    mv temp/{{ PLUGIN_SLUG }} temp/MzSTools
    cd temp
    zip -r $(cd ../ && ls -1 {{ PLUGIN_SLUG }}.*.zip) MzSTools
    cp *.zip ../
    cd ..
    rm -rf temp
    mv "$(find . -name '{{ PLUGIN_SLUG }}.*.zip')" "$(find . -name '{{ PLUGIN_SLUG }}.*.zip' | sed 's/{{ PLUGIN_SLUG }}/MzSTools/')"

    just dev-link

@release-test VERSION:
    #!/bin/bash
    set -euo pipefail
    uv sync --group ci
    cp --remove-destination LICENSE {{ PLUGIN_SLUG }}/
    cp --remove-destination CHANGELOG.md {{ PLUGIN_SLUG }}/
    cp --remove-destination CREDITS.md {{ PLUGIN_SLUG }}/

    ABOUT_BACKUP=$(mktemp)
    cp {{ PLUGIN_SLUG }}/__about__.py "$ABOUT_BACKUP"

    # revert the temporary changes (also when the release fails halfway)
    revert() {
        if [ -d MzSTools ]; then
            mv MzSTools {{ PLUGIN_SLUG }}
        fi
        sed -i 's/plugin_path = "MzSTools"/plugin_path = "{{ PLUGIN_SLUG }}"/g' pyproject.toml
        cp "$ABOUT_BACKUP" {{ PLUGIN_SLUG }}/__about__.py
        rm -f "$ABOUT_BACKUP"
        git reset -q -- MzSTools
        just dev-link
    }
    trap revert EXIT

    # enforce DEBUG_MODE to False
    sed -i 's/DEBUG_MODE: bool = True/DEBUG_MODE: bool = False/g' {{ PLUGIN_SLUG }}/__about__.py
    # change main plugin directory name to MzSTools for compatibility with older versions of the plugin
    mv {{ PLUGIN_SLUG }} MzSTools
    # change plugin_path in pyproject.toml
    sed -i 's/plugin_path = "{{ PLUGIN_SLUG }}"/plugin_path = "MzSTools"/g' pyproject.toml
    # the renamed directory must be tracked to be included in the archive (git archive), including the copied
    # LICENSE/CHANGELOG.md/CREDITS.md (ignored only under the mzs_tools path); stage only that directory
    git add MzSTools

    # run qgis-plugin-ci release without github token and osgeo auth
    uv run qgis-plugin-ci release -c {{ VERSION }}

pull-docker-qgis VERSION="ltr":
    docker pull qgis/qgis:{{ VERSION }}

# set VERSION to an available tag (https://hub.docker.com/r/qgis/qgis/tags)
# eg. "stable-resolute" (4.4), "ltr" (3.44.xx), "3.34-bookworm"
run-docker-qgis VERSION="ltr" QGIS_PYTHON_PATH=".local/share/QGIS/QGIS3/profiles/default/python" QGIS4_PYTHON_PATH=".local/share/QGIS/QGIS4/profiles/default/python":
    #!/bin/bash
    just pull-docker-qgis {{ VERSION }}
    xhost +local:
    mkdir -p ${HOME}/{{ QGIS_PYTHON_PATH }}/plugins
    mkdir -p ${HOME}/{{ QGIS4_PYTHON_PATH }}/plugins
    docker run --rm --name qgis_master \
        -it \
        -e DISPLAY=$DISPLAY \
        -v /tmp/.X11-unix:/tmp/.X11-unix \
        -v ${HOME}/{{ QGIS_PYTHON_PATH }}/plugins:/home/quser/.local/share/QGIS/QGIS3/profiles/default/python/plugins \
        -v ${HOME}/{{ QGIS4_PYTHON_PATH }}/plugins:/home/quser/.local/share/QGIS/QGIS4/profiles/default/python/plugins \
        -v $(pwd)/{{ PLUGIN_SLUG }}:/home/quser/.local/share/QGIS/QGIS3/profiles/default/python/plugins/{{ PLUGIN_SLUG }} \
        -v $(pwd)/{{ PLUGIN_SLUG }}:/home/quser/.local/share/QGIS/QGIS4/profiles/default/python/plugins/{{ PLUGIN_SLUG }} \
        -v ${HOME}:/home/host \
        -e HOME=/home/quser \
        -e LC_ALL=C.utf8 \
        -e LANG=C.utf8 \
        -e PYTHONPATH=/usr/share/qgis/python \
        --user ${USER_ID}:${GROUP_ID} \
        qgis/qgis:{{ VERSION }} bash -c "apt update && apt install -y --no-install-recommends default-jre && qgis"

# build docker image for QGIS 4 (latest)
# until an official docker image for QGIS 4 is available,
# this is using qgis/qgis3-ubuntu-qt6-build-deps-bin-only (Ubuntu 25.10)
# use VERSION="nightly" to build with latest QGIS master branch (4.1), or VERSION="latest" to build with latest QGIS 4.0 release
build-docker-qgis4 VERSION="latest":
    #!/bin/bash
    cd docker
    if [ "{{ VERSION }}" = "nightly" ]; then
        sed -i 's/URIs: https:\/\/qgis.org\/ubuntu/URIs: https:\/\/qgis.org\/ubuntu-nightly/g' qgis-qt6-ubuntu.dockerfile
    fi
    docker build -t qgis4-ubuntu:{{ VERSION }} -f ./qgis-qt6-ubuntu.dockerfile .
    if [ "{{ VERSION }}" = "nightly" ]; then
        sed -i 's/URIs: https:\/\/qgis.org\/ubuntu-nightly/URIs: https:\/\/qgis.org\/ubuntu/g' qgis-qt6-ubuntu.dockerfile
    fi

# start QGIS 4 version with docker on Linux, mounting plugin and host home directory for config and data persistence
# use VERSION="nightly" to run with latest QGIS master branch (4.1), or VERSION="latest" to run with latest QGIS release
run-docker-qgis4 VERSION="latest" QGIS_PYTHON_PATH=".local/share/QGIS/QGIS4/profiles/default/python":
    #!/bin/bash
    xhost +local:
    mkdir -p ${HOME}/{{ QGIS_PYTHON_PATH }}/plugins
    docker run --rm --name qgis_master \
        -it \
        -e DISPLAY=$DISPLAY \
        -v /tmp/.X11-unix:/tmp/.X11-unix \
        -v ${HOME}/{{ QGIS_PYTHON_PATH }}/plugins:/home/quser/.local/share/QGIS/QGIS4/profiles/default/python/plugins \
        -v $(pwd)/{{ PLUGIN_SLUG }}:/home/quser/.local/share/QGIS/QGIS4/profiles/default/python/plugins/{{ PLUGIN_SLUG }} \
        -v ${HOME}:/home/host \
        -e HOME=/home/quser \
        -e LC_ALL=C.utf8 \
        -e LANG=C.utf8 \
        -e PYTHONPATH=/usr/share/qgis/python \
        --user ${USER_ID}:${GROUP_ID} \
        qgis4-ubuntu:{{ VERSION }} qgis

# build docker image for QGIS 3.44 with Qt6 on Linux, compiling QGIS from source
# build-image-qgis-qt6-linux-build:
#     #!/bin/bash
#     cd docker
#     docker build -t qgis-qt6-linux:3_44 -f ./qgis-qt6-linux-build.dockerfile .

# build docker image for QGIS 3.44 with Qt6 on Linux, without compiling QGIS from source, for use with mounted QGIS build
# build-image-qgis-qt6-linux-deps-only:
#     #!/bin/bash
#     cd docker
#     docker build -t qgis-qt6-linux-deps-only:3_44 -f ./qgis-qt6-linux-deps-only.dockerfile .

# start QGIS 3.44 with Qt6 from docker image with compiled QGIS
# run-qgis-qt6-linux QGIS_PROFILE_PATH=".local/share/QGIS/QGIS3/profiles/default":
#     #!/bin/bash
#     xhost +local:
#     cd docker
#     docker run -it --rm \
#         -e DISPLAY=$DISPLAY \
#         -e LC_ALL=C.utf8 \
#         -e LANG=C.utf8 \
#         -v /tmp/.X11-unix:/tmp/.X11-unix \
#         -v ${HOME}/{{ QGIS_PROFILE_PATH }}:/home/quser/.local/share/QGIS/QGIS3/profiles/default \
#         -v ${HOME}/GIT/mzs-tools/mzs_tools:/home/quser/.local/share/QGIS/QGIS3/profiles/default/python/plugins/mzs_tools \
#         qgis-qt6-linux:3_44 \
#         ./QGIS/build/output/bin/qgis

# start QGIS 3.44 with Qt6 from docker image with mounted QGIS build directory
# run-qgis-qt6-linux-binmount QGIS_PROFILE_PATH=".local/share/QGIS/QGIS3/profiles/default":
#     #!/bin/bash
#     xhost +local:
#     cd docker
#     docker run -it --rm \
#         -e DISPLAY=$DISPLAY \
#         -e LC_ALL=C.utf8 \
#         -e LANG=C.utf8 \
#         -v /tmp/.X11-unix:/tmp/.X11-unix \
#         -v ${HOME}/QGIS:/home/quser/QGIS \
#         -v ${HOME}/{{ QGIS_PROFILE_PATH }}:/home/quser/.local/share/QGIS/QGIS3/profiles/default \
#         -v ${HOME}/GIT/mzs-tools/mzs_tools:/home/quser/.local/share/QGIS/QGIS3/profiles/default/python/plugins/mzs_tools \
#         -v ${HOME}/temp:/home/quser/temp \
#         qgis-qt6-linux-deps-only:3_44 \
#         ./QGIS/build/output/bin/qgis

# run-qgis-qt6-ubuntu-binmount QGIS_PROFILE_PATH=".local/share/QGIS/QGIS3/profiles/default":
#     #!/bin/bash
#     xhost +local:
#     cd docker
#     docker run -it --rm \
#         -e DISPLAY=$DISPLAY \
#         -e QT_X11_NO_MITSHM=1 \
#         --network host \
#         -e LC_ALL=C.utf8 \
#         -e LANG=C.utf8 \
#         -e QGIS_PREFIX_PATH=/home/quser/QGIS/build/output \
#         -v /tmp/.X11-unix:/tmp/.X11-unix:rw \
#         -v ${HOME}/{{ QGIS_PROFILE_PATH }}:/home/quser/.local/share/QGIS/QGIS3/profiles/default \
#         -v ${HOME}/GIT/mzs-tools/mzs_tools:/home/quser/.local/share/QGIS/QGIS3/profiles/default/python/plugins/mzs_tools \
#         -v ${HOME}/temp:/home/quser/temp \
#         qgis-qt6-ubuntu-build:master \
#         ./QGIS/build/output/bin/qgis

# run pyqt6 migration script: https://github.com/qgis/QGIS/wiki/Plugin-migration-to-be-compatible-with-Qt5-and-Qt6
# pyqt5-to-pyqt6:
#     #!/bin/bash
#     docker pull registry.gitlab.com/oslandia/qgis/pyqgis-4-checker/pyqgis-qt-checker:latest
#     docker run --rm -v "$(pwd):/home/pyqgisdev/" registry.gitlab.com/oslandia/qgis/pyqgis-4-checker/pyqgis-qt-checker:latest pyqt5_to_pyqt6.py --logfile /home/pyqgisdev/pyqt6_checker.log .
