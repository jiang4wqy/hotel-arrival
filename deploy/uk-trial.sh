#!/bin/sh
set -eu

config_dir=/opt/hotel-arrival-trial
script=$(readlink -f "$0")
cd "$(dirname "$script")/.."

case "${1:-}" in
    build|check|up|ps) ;;
    *) echo 'Usage: uk-trial.sh {build|check|up|ps}' >&2; exit 2 ;;
esac

for file in "$config_dir/trial.env" "$config_dir/model.env"; do
    if [ ! -f "$file" ] || [ ! -r "$file" ]; then
        echo "Missing or unreadable: $file" >&2
        exit 1
    fi
    case "$(stat -c %a "$file")" in
        400|600) ;;
        *) echo "Set owner-only permissions (0400 or 0600) on $file" >&2; exit 1 ;;
    esac
done

unset DEMO_USER DEMO_PASSWORD HOTELARRIVAL_DEEPSEEK_API_KEY
export HOTEL_PORT=18080
compose() {
    docker compose --project-name hotel-uk-trial \
        --env-file "$config_dir/trial.env" --env-file "$config_dir/model.env" \
        -f compose.yaml -f deploy/uk-trial.compose.yaml "$@"
}

verify_role_images() {
    ids=""
    for role in profile datasets analysis; do
        image=$(compose config --images "$role")
        role_env=$(docker image inspect --format '{{range .Config.Env}}{{if eq (index (split . "=") 0) "ROLE"}}{{println .}}{{end}}{{end}}' "$image")
        if [ "$role_env" != "ROLE=$role" ]; then
            echo "Image $image has the wrong default ROLE" >&2
            return 1
        fi
        id=$(docker image inspect --format '{{.Id}}' "$image")
        case " $ids " in
            *" $id "*) echo "Image $image shares its ID with another role" >&2; return 1 ;;
        esac
        ids="$ids $id"
    done
}

# A dotenv parse error can include the offending line.
if ! compose config --quiet >/dev/null 2>&1; then
    echo 'Compose validation failed. Check both protected env files, the release tag and the Compose installation.' >&2
    exit 1
fi

case "$1" in
    check) compose config --images ;;
    ps) compose ps ;;
    build)
        if ! docker buildx version >/dev/null 2>&1; then
            export DOCKER_BUILDKIT=0
        fi
        for role in profile datasets analysis; do
            image=$(compose config --images "$role")
            base_image=${HOTEL_TRIAL_BASE_IMAGE:-hotel-arrival-uk-app:${image##*:}}
            docker image inspect --format '{{.Id}}' "$base_image" >/dev/null
            docker build --build-arg "BASE_IMAGE=$base_image" --build-arg "SERVICE_ROLE=$role" \
                -t "$image" deploy/uk-trial-role
        done
        verify_role_images ;;
    up)
        verify_role_images
        compose up -d --no-build --pull never --wait
        # nginx resolves upstream names at configuration load.
        compose exec -T gateway nginx -s reload ;;
esac
