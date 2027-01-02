#!/usr/bin/env bash
# Cập nhật ứng dụng đang chạy lên bản main mới nhất, không đụng n8n, nginx, .env.
#   bash update.sh            sao lưu rồi cập nhật; bản mới không chạy được thì tự quay lại
#   bash update.sh rollback   quay về bản trước lần cập nhật gần nhất
# Tự tìm ứng dụng qua cổng đang mở (mặc định 8010, đổi bằng biến PORT).
set -euo pipefail
PORT=${PORT:-8010}
KEEP=autopost-app:truoc-cap-nhat
stop() { echo "DỪNG: $*" >&2; exit 1; }

id=$(docker ps -q --filter "publish=$PORT")
if [ -z "$id" ]; then  # ứng dụng đang tắt: dò theo cấu hình cổng
  id=$(for c in $(docker ps -aq); do
    docker inspect -f '{{.Id}} {{range .HostConfig.PortBindings}}{{range .}}{{.HostPort}} {{end}}{{end}}' "$c"
  done | awk -v p="$PORT" '{for (i = 2; i <= NF; i++) if ($i == p) {print $1; break}}')
fi
[ -n "$id" ] && [ "$(wc -l <<<"$id")" = 1 ] || stop "không tìm thấy đúng một container ở cổng $PORT. Chạy 'docker ps' rồi gửi kết quả."
label() { docker inspect -f "{{index .Config.Labels \"com.docker.compose.$1\"}}" "$id"; }
dir=$(label project.working_dir) project=$(label project) service=$(label service)
image=$(docker inspect -f '{{.Config.Image}}' "$id") old=$(docker inspect -f '{{.Image}}' "$id")
[ -n "$dir" ] && [ -d "$dir" ] || stop "container ở cổng $PORT không chạy bằng docker compose."
docker cp -q "$id:/data/autopost.db" - >/dev/null 2>&1 || stop "container ở cổng $PORT không phải ứng dụng autopost."
files=()
IFS=, read -ra list <<<"$(label project.config_files)"
for f in "${list[@]}"; do files+=(-f "$f"); done
cd "$dir"
compose() { docker compose -p "$project" "${files[@]}" "$@"; }
echo "Ứng dụng: $dir (project $project, service $service)"

healthy() {
  for _ in $(seq 30); do
    curl -fsS "http://127.0.0.1:$PORT/health" >/dev/null 2>&1 && return 0
    sleep 2
  done
  return 1
}
back() {
  # Bản cũ coi mọi phiên là quản trị viên, nên phải đăng xuất tất cả trước. Dữ liệu khác giữ nguyên:
  # chép đè database cũ có thể làm đăng trùng những bài vừa đăng.
  compose stop "$service"
  compose run --rm --no-deps -T --entrypoint python "$service" -c \
    "import sqlite3; c=sqlite3.connect('/data/autopost.db'); c.execute('delete from session'); c.commit()"
  docker tag "$KEEP" "$image"
  compose up -d --no-deps --no-build "$service"
  healthy || stop "bản cũ cũng chưa trả lời. Gửi kết quả: docker logs --tail 50 \$(docker ps -aq --filter name=$project)"
}

if [ "${1:-}" = rollback ]; then
  docker image inspect "$KEEP" >/dev/null 2>&1 || stop "chưa có bản trước để quay về."
  back
  echo "XONG: đã quay về bản trước. Hãy đăng nhập lại."
  exit
fi

git rev-parse --git-dir >/dev/null 2>&1 || stop "$dir không phải thư mục git. Gửi kết quả: ls -la $dir"
git pull --ff-only origin main || stop "không kéo được code mới, chưa thay đổi gì. Gửi kết quả: git -C $dir status"
# Chạy lại khi không có gì mới thì thoát, để "bản trước" không bị ghi đè bằng chính bản này.
now=$(mktemp -d)
docker cp -q "$id:/app/autopost" "$now/"
if diff -rq -x __pycache__ "$now/autopost" app/autopost >/dev/null && healthy; then
  echo "XONG: ứng dụng đã là bản mới nhất, không cần làm gì."
  exit
fi

# Giữ bản đang chạy trước khi build, kẻo Docker dọn mất. Image gốc đã mất thì chụp lại từ container.
docker tag "$old" autopost-app:dang-chay 2>/dev/null || docker commit "$id" autopost-app:dang-chay >/dev/null ||
  stop "không giữ lại được bản đang chạy, chưa thay đổi ứng dụng."
compose build "$service"
docker tag autopost-app:dang-chay "$KEEP"
docker rmi autopost-app:dang-chay >/dev/null

backup=/root/autopost-backup-$(date +%Y%m%d-%H%M%S)
(umask 077; mkdir -p "$backup")
compose stop "$service"
trap 'compose start "$service"' ERR
docker cp -q "$id:/data/autopost.db" "$backup/"
docker cp -q "$id:/data/settings.json" "$backup/" 2>/dev/null || true  # chưa lưu cấu hình trên web thì không có
if [ -f .env ]; then cp -p .env "$backup/"; fi
[ -s "$backup/autopost.db" ]
trap - ERR
echo "Đã sao lưu vào $backup"

if compose up -d --no-deps "$service" && healthy; then
  echo "XONG: bản mới $(git log -1 --format=%h) đang chạy."
else
  docker logs --tail 40 "$(compose ps -aq "$service")" || true
  echo "Bản mới không chạy được, đang quay lại bản cũ..."
  back
  stop "đã quay lại bản cũ. Gửi phần log ở trên."
fi
