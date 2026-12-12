set -eu
marker=$1
fallback=$2
share=$3
data_env=$4
shift 4
if [ -d "$share/$marker" ]; then
    cd "$share"
elif [ -d "$fallback/$marker" ]; then
    cd "$fallback"
else
    echo "Share the data directory with the machine at $share." >&2
    exit 1
fi
export "$data_env=$PWD"
cd "$marker"
export PATH="$HOME/.local/bin:$PATH" PYTHONDONTWRITEBYTECODE=1
pytest_requirement=$1
shift
exec uv run --no-project --with "$pytest_requirement" python -m pytest "$@"
