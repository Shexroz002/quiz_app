#!/usr/bin/env bash
# Test_baza testlarini va rasmlarini serverga tizim testi sifatida yuklaydi.
#
#   tool/upload_quizzes.sh <SERVER_IP>            # deploy foydalanuvchisi bilan
#   tool/upload_quizzes.sh root@<SERVER_IP>       # boshqa foydalanuvchi bilan
#
# Parol faqat ulanishda, bir marta so'raladi va hech qayerga yozilmaydi: qolgan
# buyruqlar o'sha ochiq ulanishdan o'tadi. sudo kerak emas, chunki fayllarni
# konteynerning o'zi yozadi. Foydalanuvchi docker guruhida (yoki root) bo'lsin.
#
# Xato chiqsa, skript shu yerda to'xtaydi. Qayta yurgizish xavfsiz: bazada bor
# test ikkinchi marta yozilmaydi.
set -euo pipefail

if [[ $# -ne 1 || $1 == -* ]]; then
    echo "Ishlatish: $0 [foydalanuvchi@]<SERVER_IP>" >&2
    exit 2
fi
server=$1
[[ $server == *@* ]] || server="deploy@$server"

test_baza=${TEST_BAZA:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../../Test_baza" && pwd)}
json=$test_baza/quiz_json/quiz_json.json
images=$test_baza/quiz_image
[[ -s $json && -d $images ]] || { echo "JSON yoki rasmlar topilmadi: $test_baza" >&2; exit 1; }

socket_dir=$(mktemp -d)
socket=$socket_dir/ssh
cleanup() {
    ssh -S "$socket" -O exit "$server" 2>/dev/null || true
    rm -rf "$socket_dir"
}
trap cleanup EXIT

step() { printf '\n== %s\n' "$*"; }
remote() { ssh -S "$socket" -o ControlMaster=no -o BatchMode=yes "$server" "$1"; }
importer="docker exec quiz_back python tool/import_quizzes.py /tmp/quiz_json.json"

step "Serverga ulanish: $server"
ssh -M -S "$socket" -o ControlPersist=yes -o ServerAliveInterval=30 -fN "$server"

step "Yangi kod ishlayotganini tekshirish"
remote "docker exec quiz_back grep -q 'GenerateType.PDF' app/repositories/duel/duel_repo.py &&
        docker exec quiz_back test -f tool/import_quizzes.py" </dev/null || {
    echo "quiz_back konteyneri eski kodda, ishlamayapti yoki docker'ga ruxsat yo'q. Hech narsa o'zgarmadi." >&2
    exit 1
}

step "Bazadan zaxira olish"
remote 'bash -euo pipefail -c '\''
    umask 077
    file=$HOME/pg-before-import-$(date +%F-%H%M%S).sql.gz
    docker exec quiz-db sh -c "pg_dump -U \"\$POSTGRES_USER\" \"\$POSTGRES_DB\"" | gzip > "$file"
    ls -lh "$file"'\''' </dev/null

step "Rasmlarni yuklash ($(du -sh "$images" | cut -f1))"
tar -C "$images" -czf - . |
    remote "docker exec -i quiz_back sh -c 'mkdir -p media/quiz/system && tar --no-same-owner -xzf - -C media/quiz/system'"

step "JSON'ni yuklash"
remote "docker exec -i quiz_back sh -c 'cat > /tmp/quiz_json.json'" <"$json"

step "Sinov, bazaga yozmasdan"
remote "$importer --dry-run" </dev/null

step "Import"
remote "$importer" </dev/null

step "Tekshirish: qayta yurgizilganda 0 ta test yozilishi kerak"
result=$(remote "$importer" </dev/null)
echo "$result"
[[ $result == "Yozildi: 0 ta test,"* ]] || { echo "Kutilmagan natija." >&2; exit 1; }
image=$(basename "$(find "$images" -name '*.png' -print -quit)")
remote "docker exec quiz_back curl -fsS -o /dev/null http://127.0.0.1:8000/media/quiz/system/$image" </dev/null
echo "Rasm API orqali ochildi: $image"
remote "docker exec quiz_back rm -f /tmp/quiz_json.json" </dev/null

step "Tayyor"
