# Source this helper from Bash. Only wrap already compact, safe output.
max_copy_begin() {
    printf '%s\n' '===== COPY OUTPUT TỪ ĐÂY ====='
}
max_copy_end() {
    printf '%s\n' '===== HẾT OUTPUT ====='
}
# Pass an external command, e.g. bash compact-qa.sh, not a shell function.
# The wrapped command must suppress raw logs and credentials itself.
max_copy_run() {
    local rc=0
    max_copy_begin
    "$@" || rc=$?
    max_copy_end
    return "$rc"
}
