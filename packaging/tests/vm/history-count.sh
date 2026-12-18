# Sourced by the disposable VM checks. Select the fixture on read-only media.
history_count=220001
if [[ -f /lab/history.count ]]; then history_count=$(cat /lab/history.count); fi
case "$history_count" in
    220001) history_digest=89ea0173aa45c22c14b89c77b955f4b3 ;;
    250001) history_digest=745241fd3a37d1326674e5b2cdb49290 ;;
    *) echo 'Unexpected synthetic history count' >&2; exit 2 ;;
esac
history_last=$((1000000 + history_count))
