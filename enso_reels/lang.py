"""화면에 보이는 글의 언어. 코드에는 한국어로 쓰고 tr() 이 지금 언어의 글을 돌려준다. 기록(log.txt)은 늘 한국어로 남긴다."""
from __future__ import annotations

LANGS = {"ko": "한국어", "en": "English", "id": "Bahasa Indonesia"}
_now = "ko"

# 한국어: (영어, 인도네시아어). 게임에 나오는 말은 ENSO 의 영어판·인도네시아어판과 같게 쓴다 (latar, kesulitan, kombo, pratinjau …)
TEXTS = {
    "ENSO Reels {edition} 연결 포트를 열 수 없습니다. 기존 ENSO Reels를 트레이에서 종료해 주세요.": (
        "Can't open the ENSO Reels {edition} port. Quit the previous ENSO Reels from the system tray.",
        "Port ENSO Reels {edition} tidak dapat dibuka. Tutup ENSO Reels sebelumnya dari baki sistem."),
    "기존 ENSO Reels에서 게임 연결을 먼저 설정해 주세요.": (
        "Set up the game connection in the original ENSO Reels first.",
        "Siapkan koneksi gim di ENSO Reels asli terlebih dahulu."),
    "영상 검사": ("Video check", "Pemeriksaan video"),
    "자격 증명 확인": ("Credential check", "Pemeriksaan kredensial"),
    "계정 확인": ("Account check", "Pemeriksaan akun"),
    "게시 한도 조회": ("Publishing limit check", "Pemeriksaan batas publikasi"),
    "업로드 컨테이너 생성": ("Upload container creation", "Pembuatan kontainer unggahan"),
    "MP4 업로드": ("MP4 upload", "Unggahan MP4"),
    "영상 처리 상태 조회": ("Video processing check", "Pemeriksaan pemrosesan video"),
    "최종 게시": ("Final publication", "Publikasi akhir"),
    "ENSO 릴스": ("ENSO Reels", "ENSO Reels"),
    "설정": ("Settings", "Pengaturan"),
    "저장": ("Save", "Simpan"),
    "취소": ("Cancel", "Batal"),
    "편집": ("Edit", "Edit"),
    "폴더 열기": ("Open folder", "Buka folder"),
    "폴더 고르기": ("Choose folder", "Pilih folder"),
    "글 복사": ("Copy caption", "Salin caption"),
    "복사됨": ("Copied", "Disalin"),
    "소개 글을 복사해요": ("Copies the caption text", "Menyalin teks caption"),
    "릴스로 제작": ("Make reel", "Buat reel"),
    "다시 만들기": ("Try again", "Coba lagi"),
    "다시 제작": ("Make again", "Buat ulang"),
    "제목 없음": ("Untitled", "Tanpa judul"),

    # 영상 자막과 게시
    "디자인": ("Design", "Desain"),
    "자막": ("Subtitles", "Teks"),
    "게시": ("Post", "Kirim"),
    "영상 자막": ("Video subtitles", "Teks video"),
    "추가": ("Add", "Tambah"),
    "삭제": ("Delete", "Hapus"),
    "자막을 입력하세요. Enter로 줄을 바꿔요.": ("Type your text. Press Enter for a new line.", "Ketik teks. Tekan Enter untuk baris baru."),
    "화면에서 글자를 끌어 옮기고 모서리로 크기를 바꿔요.": ("Drag text to move it or drag a corner to resize.", "Seret teks untuk memindahkannya atau sudutnya untuk mengubah ukuran."),
    "글자 크기": ("Font size", "Ukuran teks"),
    "글자색": ("Text color", "Warna teks"),
    "글자를 끌어서 고르고 색을 누르면 그 글자만 바뀌어요.": (
        "Select words, then press a color to change only those.", "Pilih kata, lalu tekan warna untuk mengubah kata itu saja."),
    "Day 1 넣기": ("Add “Day 1”", "Tambah “Day 1”"),
    "Day 1 of playing OSU! … 글을 넣어요": ("Adds the text “Day 1 of playing OSU! …”", "Menambah teks “Day 1 of playing OSU! …”"),
    "다음 osu! 릴스에도 넣기 (Day 수는 날마다 +1)": (
        "Also in my next osu! reels (Day +1 daily)", "Juga di reel osu! berikutnya (Day +1)"),
    "마지막 줄 강조": ("Highlight last line", "Sorot baris akhir"),
    "외곽선 색": ("Outline color", "Warna garis"),
    "외곽선 두께": ("Outline width", "Tebal garis"),
    "표시 시간 · 릴스 기준 초": ("Timing · seconds in the reel", "Waktu · detik dalam reel"),
    "표시 시작": ("Start", "Mulai"),
    "표시 종료": ("End", "Selesai"),
    "끝까지": ("To end", "Hingga akhir"),
    "현재 시각": ("Use current", "Saat ini"),
    "처음부터 끝까지 보이기": ("Show from start to end", "Tampilkan dari awal"),
    "자막 {i}은(는) {time}부터 나와요.": ("Subtitle {i} only appears from {time}.", "Teks {i} baru muncul dari {time}."),
    "자막 시작으로 이동": ("Go to subtitle start", "Ke awal teks"),
    "자막 {i}의 시작과 종료를 릴스 길이에 맞게 확인해 주세요.": ("Check the start and end of subtitle {i} against the reel length.", "Periksa waktu teks {i} sesuai durasi reel."),
    "자막 종료를 시작보다 늦게 설정해 주세요.": ("Set the subtitle end after its start.", "Akhir teks harus setelah waktu mulai."),
    "자막을 그리지 못했어요.": ("Could not render the subtitles.", "Gagal membuat teks."),
    "Instagram 게시글": ("Instagram caption", "Caption Instagram"),
    "제목은 게시글 첫 줄에 들어가요.": ("The title is the first line of your caption.", "Judul menjadi baris pertama caption."),
    "릴스 제목": ("Reel title", "Judul reel"),
    "설명": ("Description", "Deskripsi"),
    "해시태그 · 공백 또는 쉼표로 구분": ("Hashtags · spaces or commas", "Tagar · spasi atau koma"),
    "소개 글 불러오기": ("Use generated description", "Pakai deskripsi otomatis"),
    "Instagram 자동 게시": ("Post to Instagram", "Kirim ke Instagram"),
    "게시할 계정 @아이디": ("Account @username", "Akun @pengguna"),
    "이번 제작 후 바로 게시": ("Post this reel after export", "Kirim reel ini setelah ekspor"),
    "릴스 제작 후 Instagram에 게시": ("Make and post to Instagram", "Buat dan kirim ke Instagram"),
    "게시할 Instagram 아이디를 확인해 주세요.": ("Check the Instagram username.", "Periksa nama pengguna Instagram."),
    "게시할 영상은 3초 이상, 15분 이하여야 해요.": ("Post videos between 3 seconds and 15 minutes.", "Durasi video harus 3 detik hingga 15 menit."),
    "게시 중단 요청": ("Request cancellation", "Minta pembatalan"),
    "Instagram 릴스에 게시했어요.": ("Posted to Instagram Reels.", "Dikirim ke Instagram Reels."),
    "게시를 중단했어요. MP4는 저장했어요.": ("Posting stopped. MP4 saved.", "Pengiriman dihentikan. MP4 disimpan."),
    "게시 결과를 확인하지 못했어요. 재시도 전에 Instagram에서 확인해 주세요.": ("Could not confirm publication. Check Instagram before retrying.", "Status kiriman belum pasti. Periksa Instagram sebelum mencoba lagi."),
    "Instagram 전송이 실패했어요. MP4는 저장했어요.": ("Instagram upload failed. MP4 saved.", "Gagal mengunggah ke Instagram. MP4 disimpan."),
    "Meta가 요청을 거부했어요. '토큰 넣기'로 새 토큰을 넣어 보고, 그래도 안 되면 앱 권한을 확인해 주세요.": (
        "Meta denied the request. Try a new token with “Add token”. If that doesn't help, check the app permissions.",
        "Meta menolak permintaan. Coba token baru lewat “Isi token”. Jika tetap gagal, periksa izin aplikasi."),
    "게시 한도에 도달했어요. 나중에 다시 시도해 주세요.": ("Posting limit reached. Try again later.", "Batas kiriman tercapai. Coba lagi nanti."),
    "완성된 영상의 길이, 크기 또는 형식이 Instagram 조건에 맞지 않아요.": ("Check the video duration, size and format for Instagram.", "Periksa durasi, ukuran dan format video untuk Instagram."),
    "영상에 누락된 효과가 있어요. 저장한 MP4를 확인한 뒤 게시해 주세요.": ("Some effects are missing. Check the MP4 before posting.", "Beberapa efek hilang. Periksa MP4 sebelum mengirim."),
    "등록된 계정과 게시할 아이디가 달라 전송을 중단했어요.": ("Stopped because the account did not match the username.", "Dihentikan karena akun dan nama pengguna berbeda."),

    # 자막 템플릿
    "자막 템플릿": ("Subtitle templates", "Template teks"),
    "저장한 템플릿이 없어요": ("No templates yet", "Belum ada template"),
    "불러오기": ("Load", "Muat"),
    "지금 자막을 템플릿으로 저장": ("Save current as template", "Simpan sebagai template"),
    "템플릿 이름 (같은 이름이 있으면 바뀌어요)": (
        "Template name (an existing one is replaced)", "Nama template (nama yang sama akan diganti)"),
    "'{name}' 템플릿을 지울까요?": ("Delete the template “{name}”?", "Hapus template “{name}”?"),
    "지금 적은 자막을 지우고 불러올까요?": (
        "Replace the current subtitles with this template?", "Ganti teks saat ini dengan template ini?"),
    "자막을 먼저 적어 주세요.": ("Write a subtitle first.", "Tulis teks dulu."),

    # 해시태그 묶음
    "해시태그 고르기": ("Pick hashtags", "Pilih tagar"),
    "5개까지만 돼요": ("5 at most", "Maksimal 5"),
    "보컬로이드": ("Vocaloid", "Vocaloid"),
    "리듬게임": ("Rhythm games", "Game ritme"),
    "게임": ("Games", "Game"),
    "그림": ("Art", "Seni"),
    "음악·애니": ("Music & anime", "Musik & anime"),
    "릴스": ("Reels", "Reels"),
    "내 태그": ("My tags", "Tagar saya"),
    "이 묶음에 태그 더하기": ("Add a hashtag to this group", "Tambah tagar ke grup ini"),
    "더할 해시태그": ("Hashtag to add", "Tagar baru"),
    "목록에서 빼기": ("Remove from the list", "Hapus dari daftar"),
    "인스타는 해시태그를 5개까지만 받아요. 몇 개 빼 주세요.": (
        "Instagram allows only 5 hashtags. Remove some.", "Instagram hanya menerima 5 tagar. Kurangi dulu."),
    "게시글은 2,200자, 언급 20개까지 가능해요.": (
        "Limit your caption to 2,200 characters and 20 mentions.", "Batas caption 2.200 karakter dan 20 sebutan."),

    # 인스타에 올리기
    "막히면 임시 주소로 다시 올리기": ("If blocked, retry via a temporary link", "Jika gagal, lewat tautan sementara"),
    "인스타가 영상을 바로 못 받으면, 게시가 끝날 때까지만 그 영상 하나를 임시 주소(Cloudflare)로 열어서 받아 가게 해요": (
        "If Instagram can't take the video directly, only this video is opened at a temporary address (Cloudflare) "
        "until the post is done, so Instagram can fetch it",
        "Jika Instagram tidak bisa menerima video langsung, hanya video ini dibuka di alamat sementara (Cloudflare) "
        "sampai kiriman selesai, supaya Instagram bisa mengambilnya"),
    "Instagram에 게시하는 중…": ("Posting to Instagram…", "Mengirim ke Instagram…"),
    "인스타에 올리는 중… {n}%": ("Uploading to Instagram… {n}%", "Mengunggah ke Instagram… {n}%"),
    "인스타가 영상을 처리하는 중…": ("Instagram is processing the video…", "Instagram sedang memproses video…"),
    "임시 주소로 다시 올리는 중…": ("Retrying via a temporary link…", "Mencoba lagi lewat tautan sementara…"),
    "게시하는 중…": ("Publishing…", "Menerbitkan…"),
    "막힌 곳  {where}": ("Stuck at  {where}", "Berhenti di  {where}"),
    "임시 주소로 올리기": ("Upload via a temporary link", "Unggah lewat tautan sementara"),
    "임시 주소를 못 받음: ": ("Couldn't get a temporary address: ", "Gagal mendapat alamat sementara: "),
    "cloudflared 가 들어 있지 않음": ("cloudflared is missing", "cloudflared tidak ada"),
    "인스타 토큰이 없어요. '토큰 넣기'를 눌러 주세요.": (
        "No Instagram token yet. Press “Add token”.", "Belum ada token Instagram. Tekan “Isi token”."),
    "인스타 토큰이 끝났어요. '토큰 넣기'로 새 토큰을 넣어 주세요.": (
        "Your Instagram token has expired. Press “Add token” and add a new one.",
        "Token Instagram sudah kedaluwarsa. Tekan “Isi token” dan isi yang baru."),
    "이 토큰으로는 PC에 있는 영상을 못 올려요. Facebook 로그인으로 만든 토큰(EAA로 시작)이 필요해요.": (
        "This token can't upload videos from a PC. You need one made with Facebook Login (it starts with EAA).",
        "Token ini tidak bisa mengunggah video dari PC. Perlu token dari Login Facebook (diawali EAA)."),
    "인스타그램이 이 계정의 게시를 막고 있어요. 인스타 앱에서 알림을 확인해 주세요.": (
        "Instagram is blocking posts from this account. Check the notifications in the Instagram app.",
        "Instagram memblokir kiriman dari akun ini. Periksa notifikasi di aplikasi Instagram."),
    "영상이 길어서 인스타 서버가 처리를 못 끝냈어요. '막히면 임시 주소로 다시 올리기'를 켜고 다시 올려 주세요.": (
        "Instagram's server ran out of time on this long video. Turn on “If blocked, retry via a temporary link” and post again.",
        "Server Instagram kehabisan waktu untuk video panjang ini. Nyalakan “Jika gagal, lewat tautan sementara” lalu posting lagi."),
    "Instagram에서 동영상 처리를 완료하지 못했어요. 폴더의 MP4를 직접 올려 주세요.": (
        "Instagram could not process the video. Post the MP4 from the folder yourself.",
        "Instagram gagal memproses video. Kirim sendiri MP4 dari folder."),

    "만든 릴스 인스타에 올리기": ("Post the finished reel", "Kirim reel yang sudah jadi"),
    "다시 만들지 않고, 만들어 둔 영상을 그대로 올려요": (
        "Posts the video you already made, without making it again", "Mengirim video yang sudah dibuat, tanpa membuat ulang"),
    "{time}에 만든 영상을 @{name} 계정에 올릴까요?\n그 뒤에 고친 것은 안 들어가요.": (
        "Post the video made at {time} to @{name}?\nChanges made after that are not included.",
        "Kirim video yang dibuat {time} ke @{name}?\nPerubahan sesudahnya tidak ikut."),
    "올리기": ("Post", "Kirim"),
    "만든 영상이 폴더에 없어요. 다시 제작해 주세요.": (
        "The finished video is no longer in its folder. Make it again.", "Video jadinya tidak ada lagi di folder. Buat ulang."),

    # 토큰 넣는 창
    "토큰 넣기": ("Add token", "Isi token"),
    "인스타 토큰": ("Instagram token", "Token Instagram"),
    "Facebook 로그인으로 만든 토큰을 붙여 넣으세요. EAA로 시작해요.": (
        "Paste a token made with Facebook Login. It starts with EAA.", "Tempel token dari Login Facebook. Diawali EAA."),
    "필요한 권한: ": ("Permissions needed: ", "Izin yang perlu: "),
    "토큰 만드는 곳 열기": ("Open the token maker", "Buka pembuat token"),
    "60일로 늘리는 곳 열기": ("Open the 60-day extender", "Buka perpanjangan 60 hari"),
    "확인하고 저장": ("Check and save", "Periksa dan simpan"),
    "확인하는 중…": ("Checking…", "Memeriksa…"),
    "저장하지 못했어요.": ("Couldn't save it.", "Gagal menyimpan."),
    "토큰을 다시 복사해서 붙여 넣어 주세요.": ("Copy the token again and paste it here.", "Salin lagi tokennya, lalu tempel di sini."),
    "인터넷 연결을 확인해 주세요.": ("Check your internet connection.", "Periksa koneksi internet."),
    "이 토큰으로 볼 수 있는 인스타 계정이 없어요. pages_show_list 권한과 페이스북 페이지 연결을 확인해 주세요.": (
        "This token can't see any Instagram account. Check the pages_show_list permission and the link to your Facebook Page.",
        "Token ini tidak bisa melihat akun Instagram. Periksa izin pages_show_list dan hubungan ke Halaman Facebook."),
    "이 토큰에는 @{name} 계정이 없어요. 있는 계정: {all}": (
        "This token has no account @{name}. It has: {all}", "Token ini tidak punya akun @{name}. Yang ada: {all}"),
    "토큰에 권한이 빠졌어요: {names}": ("The token lacks permissions: {names}", "Token kurang izin: {names}"),
    "토큰은 기간이 없어요. 막히면 그때 새로 넣으세요.": (
        "The token has no end date. Add a new one only if posting is refused.",
        "Token ini tanpa batas waktu. Isi yang baru hanya jika kiriman ditolak."),
    "토큰이 끝났어요. 새로 넣어 주세요.": ("The token has expired. Add a new one.", "Token kedaluwarsa. Isi yang baru."),
    "토큰이 {n}시간 뒤에 끝나요. 60일로 늘린 것을 넣으면 오래 써요.": (
        "The token ends in {n} hours. A 60-day one lasts longer.", "Token habis dalam {n} jam. Yang 60 hari lebih awet."),
    "토큰은 {day}까지 쓸 수 있어요.": ("The token works until {day}.", "Token berlaku sampai {day}."),

    # 메인 창
    "게임에 연결하기": ("Connect to the game", "Hubungkan ke game"),
    "최근에 클리어한 판": ("Recent clears", "Map yang baru diselesaikan"),
    "맵을 하나 클리어하면 여기에 떠요. 최근 5판까지 남겨 둬요.": (
        "Clear a map and it shows up here. Your last 5 clears are kept.",
        "Selesaikan satu map dan hasilnya muncul di sini. 5 permainan terakhir disimpan."),
    "다른 녹화 영상으로 만들기…": ("Make a reel from another recording…", "Buat reel dari rekaman lain…"),
    "따로 녹화한 영상": ("Imported video", "Video impor"),
    "히트 사운드 없음": ("No hitsounds", "Tanpa hitsound"),
    "릴스로 다시 제작": ("Make the reel again", "Buat ulang reel"),
    "녹화 원본 폴더 열기": ("Open recording folder", "Buka folder rekaman"),
    "녹화 지우기": ("Delete recording", "Hapus rekaman"),
    "'{name}' 녹화를 지울까요? 만든 릴스는 남아요.": (
        "Delete the recording of “{name}”? Finished reels stay.", "Hapus rekaman “{name}”? Reel yang jadi tetap ada."),
    "열기": ("Open", "Buka"),
    "종료": ("Quit", "Keluar"),
    "작업 표시줄에서 계속 켜져 있어요. 끄려면 아이콘 오른쪽 클릭 > 종료": (
        "Still running in the taskbar. To quit, right-click the icon > Quit",
        "Tetap berjalan di taskbar. Untuk keluar, klik kanan ikonnya > Keluar"),
    "다른 ENSO Reels 가 켜져 있어요. 작업 표시줄 아이콘 오른쪽 클릭 > 종료를 누르고 다시 켜 주세요.": (
        "Another ENSO Reels is still running. Right-click its taskbar icon > Quit, then open this again.",
        "ENSO Reels lain masih berjalan. Klik kanan ikonnya di taskbar > Keluar, lalu buka lagi."),
    "ENSO 와 연결할 통로를 못 열었어요. PC 를 다시 시작하고 켜 주세요.": (
        "Couldn't open a connection for ENSO. Restart your PC and try again.",
        "Tidak bisa membuka koneksi untuk ENSO. Mulai ulang PC kamu, lalu coba lagi."),

    # 게임 연결
    "ENSO 와 아직 연결되지 않았어요. 한 번만 하면 돼요.": (
        "Not connected to ENSO yet. You only set it up once.",
        "Belum terhubung ke ENSO. Cukup lakukan ini sekali."),
    "ENSO 가 깔린 폴더 (enso.exe 가 있는 곳)": (
        "ENSO folder (the one with enso.exe)", "Folder ENSO (yang berisi enso.exe)"),
    "ENSO 를 켜 주세요. 켜면 알아서 찾아요.": (
        "Open ENSO. It is found automatically once it's running.",
        "Buka ENSO. Program ini akan menemukannya sendiri."),
    "그 폴더에서 ENSO 를 못 찾았어요. ENSO 를 켜 두면 알아서 찾아요.": (
        "ENSO wasn't found in that folder. Open ENSO and it is found automatically.",
        "ENSO tidak ditemukan di folder itu. Buka ENSO agar ditemukan otomatis."),
    "ENSO 다시 켜기": ("Restart ENSO", "Mulai ulang ENSO"),
    "ENSO 를 껐다 켜면 연결돼요.": (
        "Close ENSO and open it again to connect.", "Tutup lalu buka lagi ENSO agar terhubung."),
    "ENSO 를 다시 켜는 중이에요": ("Restarting ENSO", "Memulai ulang ENSO"),
    "ENSO 와 연결하는 중이에요": ("Connecting to ENSO", "Menghubungkan ke ENSO"),
    "백신이나 VPN 이 연결을 막고 있어요. 백신에서 ENSO Reels 를 허용하고 VPN 은 꺼 주세요.": (
        "An antivirus or VPN is blocking the connection. Allow ENSO Reels in the antivirus and turn off the VPN.",
        "Antivirus atau VPN memblokir koneksi. Izinkan ENSO Reels di antivirus dan matikan VPN."),
    "ENSO 가 연결 파일을 읽지 못했어요. 기록을 복사해서 보내 주세요.": (
        "ENSO couldn't read the connection file. Copy the log and send it.",
        "ENSO tidak bisa membaca file koneksi. Salin log lalu kirimkan."),
    "기록 복사": ("Copy log", "Salin log"),
    "연결했어요. 이제 ENSO 를 켜면 돼요.": (
        "Connected. Now open ENSO.", "Terhubung. Sekarang buka ENSO."),
    "연결했어요. ENSO 를 껐다 켜야 해요. 지금 다시 켤까요?": (
        "Connected. ENSO has to restart. Restart it now?",
        "Terhubung. ENSO harus dimulai ulang. Mulai ulang sekarang?"),
    "다시 켜기": ("Restart", "Mulai ulang"),
    "나중에": ("Later", "Nanti"),
    "ENSO 가 안 꺼져요. ENSO 를 직접 끈 다음 다시 켜 주세요.": (
        "ENSO didn't close. Close it yourself, then open it again.",
        "ENSO tidak mau tertutup. Tutup sendiri, lalu buka lagi."),
    "연결하지 못했어요.": ("Couldn't connect.", "Gagal terhubung."),
    "연결을 끊지 못했어요.": ("Couldn't disconnect.", "Gagal memutus koneksi."),
    "관리자 확인 창에서 '예'를 눌러야 해요.": (
        "Press 'Yes' when Windows asks for administrator permission.",
        "Tekan 'Ya' saat Windows meminta izin administrator."),
    "ENSO 폴더에 파일을 쓸 수 없어요. 백신에서 ENSO Reels 를 허용한 다음 다시 눌러 주세요.": (
        "Files can't be written to the ENSO folder. Allow ENSO Reels in your antivirus, then press this again.",
        "Tidak bisa menulis file ke folder ENSO. Izinkan ENSO Reels di antivirus kamu, lalu tekan lagi."),
    "연결을 끊었어요. 게임은 원래대로예요.": (
        "Disconnected. The game is back to how it was.", "Koneksi diputus. Game kembali seperti semula."),

    # 설정 창
    "언어 (Language)": ("Language", "Bahasa (Language)"),
    "게임 화면에 실시간 DP 보이기": ("Show live DP on the game screen", "Tampilkan DP real-time di layar game"),
    "ENSO 를 켜면 이 프로그램도 같이 켜기": (
        "Open this program together with ENSO", "Buka program ini otomatis saat ENSO dibuka"),
    "윈도우를 켜면 이 프로그램도 같이 켜기": (
        "Open this program when Windows starts", "Buka program ini otomatis saat Windows menyala"),
    "릴스를 다 만들면 폴더 열기": ("Open the folder when a reel is done", "Buka folder saat reel selesai dibuat"),
    "소리 크기를 다른 릴스와 비슷하게 맞추기": (
        "Match the loudness of other reels", "Samakan volume suara dengan reel lain"),
    "녹화할 때 창 둘레에 노란 테두리 안 보이게": (
        "Hide the yellow border while recording", "Sembunyikan bingkai kuning saat merekam"),
    "대신 창 위에 뜬 알림도 같이 찍혀요": (
        "But notifications over the window get recorded too",
        "Tapi notifikasi yang muncul di atas jendela ikut terekam"),
    "릴스의 플레이 배경": ("Gameplay background", "Latar permainan"),
    "릴스의 뒷배경": ("Reel background", "Latar reel"),
    "릴스의 인포 창": ("Info panel", "Panel info"),
    "저장 위치": ("Save location", "Lokasi penyimpanan"),
    "바꾸기": ("Change", "Ubah"),
    "소개 글에 넣을 아이디 (비우면 레벨 도구에 저장한 것)": (
        "Username in the caption (blank = from ENSO Level Tool)",
        "Username di caption (kosong = dari ENSO Level Tool)"),
    "@아이디": ("@username", "@username"),
    "게임 연결": ("Game connection", "Koneksi game"),
    "연결됨": ("Connected", "Terhubung"),
    "연결 안 됨": ("Not connected", "Belum terhubung"),
    "ENSO 폴더를 아직 못 찾았어요": ("ENSO folder not found yet", "Folder ENSO belum ditemukan"),
    "연결 끊기": ("Disconnect", "Putuskan"),
    "연결하기": ("Connect", "Hubungkan"),
    "폴더 바꾸기": ("Change folder", "Ubah folder"),
    "릴스를 저장할 폴더": ("Folder to save reels in", "Folder untuk menyimpan reel"),
    "녹화 방법 다시 찾기": ("Detect recording method again", "Cari ulang metode perekaman"),
    "게임이 켜져 있으면 지금, 아니면 다음에 켤 때 다시 찾아요.": (
        "Checks now if the game is open, otherwise the next time you open it.",
        "Kalau game sedang terbuka, dicari sekarang. Kalau tidak, saat game dibuka lagi."),
    "기록 보기": ("View log", "Lihat log"),

    # 상태와 알림
    "ENSO 를 켜면 자동으로 연결돼요": ("Connects automatically when you open ENSO", "Otomatis terhubung saat ENSO dibuka"),
    "ENSO 연결됨. 플레이하면 자동으로 녹화해요": (
        "ENSO is connected. Your plays are recorded automatically", "ENSO terhubung. Permainanmu direkam otomatis"),
    "osu! lazer 를 켜면 자동으로 녹화해요": (
        "Records automatically when you open osu! lazer", "Otomatis merekam saat osu! lazer dibuka"),
    "osu! 와 연결하는 중이에요": ("Connecting to osu!", "Menghubungkan ke osu!"),
    "osu! 와 연결하지 못했어요. 기록을 복사해서 보내 주세요.": (
        "osu! couldn't be connected. Copy the log and send it.",
        "osu! tidak bisa terhubung. Salin log lalu kirimkan."),
    "osu! 연결됨. 플레이하면 자동으로 녹화해요": (
        "osu! is connected. Your plays are recorded automatically", "osu! terhubung. Permainanmu direkam otomatis"),
    "osu! 연결됨. 이 버전은 아직 PP 를 못 읽어서 녹화만 해요": (
        "osu! is connected. PP can't be read from this version yet, so plays are only recorded",
        "osu! terhubung. PP belum bisa dibaca dari versi ini, jadi permainanmu hanya direkam"),
    "osu! 를 녹화할 수는 있는데 PP 를 못 읽어요. 기록을 복사해서 보내 주세요.": (
        "osu! can be recorded, but its PP can't be read. Copy the log and send it.",
        "osu! bisa direkam, tetapi PP-nya tidak bisa dibaca. Salin log lalu kirimkan."),
    "녹화 중 {t}": ("Recording {t}", "Merekam {t}"),
    "녹화를 저장하는 중이에요": ("Saving the recording", "Menyimpan rekaman"),
    "이 PC 에 맞는 녹화 방법을 찾는 중이에요": (
        "Finding a recording method that works on this PC", "Mencari metode perekaman yang cocok untuk PC ini"),
    "이 PC 에서 화면 녹화가 안 돼요 (설정 > 기록 보기)": (
        "Screen recording doesn't work on this PC (Settings > View log)",
        "Perekaman layar tidak berfungsi di PC ini (Pengaturan > Lihat log)"),
    "저장 공간이 부족해요": ("Not enough disk space", "Ruang penyimpanan tidak cukup"),
    "녹화를 시작하지 못했어요": ("Couldn't start recording", "Gagal memulai perekaman"),
    "녹화하지 못했어요": ("Couldn't record", "Gagal merekam"),
    "녹화 파일을 저장하지 못했어요": ("Couldn't save the recording", "Gagal menyimpan rekaman"),
    "ENSO 소리가 녹음되지 않았어요": ("ENSO's sound wasn't recorded", "Suara ENSO tidak terekam"),
    "osu! 소리가 녹음되지 않았어요": ("osu!'s sound wasn't recorded", "Suara osu! tidak terekam"),
    "맵 음원만 넣었어요. 히트 사운드가 필요하면 다시 쳐 주세요.": (
        "Only the song was added. Play again if you want hitsounds.",
        "Hanya lagunya yang dimasukkan. Main lagi kalau butuh hitsound."),
    "화면이 까맣게 녹화됐어요": ("The recording came out black", "Hasil rekamannya hitam"),
    "다음 판부터 다른 방법으로 녹화해요. 또 그러면 게임을 창 모드로 바꿔 주세요.": (
        "The next play is recorded another way. If it happens again, switch the game to windowed mode.",
        "Permainan berikutnya direkam dengan cara lain. Kalau terjadi lagi, ubah game ke mode jendela."),
    "릴스를 만들지 못했어요": ("Couldn't make the reel", "Gagal membuat reel"),

    # 게임 안 클리어 화면 버튼
    "방금 플레이 릴스로 제작": ("Make a reel of this play", "Buat reel dari permainan ini"),
    "릴스로 제작 (히트 사운드 없음)": ("Make reel (no hitsounds)", "Buat reel (tanpa hitsound)"),
    "릴스 만드는 중…": ("Making the reel…", "Membuat reel…"),
    "릴스 만드는 중… {n}%": ("Making the reel… {n}%", "Membuat reel… {n}%"),
    "릴스 완성 · 폴더 열기": ("Reel done · Open folder", "Reel selesai · Buka folder"),
    "만들지 못했어요 · 다시 하기": ("Failed · Try again", "Gagal · Coba lagi"),
    "릴스 프로그램이 꺼져 있어요": ("ENSO Reels is not running", "ENSO Reels tidak berjalan"),

    # 편집 창
    "배치": ("Layout", "Tata letak"),
    "기본": ("Standard", "Standar"),
    "꽉 채우기": ("Fill screen", "Penuhi layar"),
    "인포 창에 보일 것": ("Shown in the info panel", "Isi panel info"),
    "osu! 프로필": ("osu! profile", "Profil osu!"),
    "기본 + 프로필": ("Basic + profile", "Dasar + profil"),
    "프로필 글자 크기": ("Profile text size", "Ukuran teks profil"),
    "이름": ("Name", "Nama"),
    "나라": ("Country", "Negara"),
    "순위": ("Ranking", "Peringkat"),
    "메달·pp·시간": ("Medals, pp, time", "Medali, pp, waktu"),
    "등급 수": ("Grades", "Jumlah nilai"),
    "기록 표": ("Stats", "Statistik"),
    "팔로워": ("Followers", "Pengikut"),
    "레벨": ("Level", "Level"),
    "osu! 아이디": ("osu! username", "Nama pengguna osu!"),
    "새로 받기": ("Refresh", "Muat ulang"),
    "프로필과 비트맵 정보를 osu! 사이트에서 다시 받아요": (
        "Gets the profile and beatmap info from the osu! website again", "Mengambil ulang profil dan info beatmap dari situs osu!"),
    "osu! 사이트에서 받는 중이에요": ("Getting it from the osu! website", "Mengambil dari situs osu!"),
    "osu! 사이트에서 못 받았어요. 아이디와 인터넷을 확인해 주세요.": (
        "Couldn't get it from the osu! website. Check the username and your internet.",
        "Gagal mengambil dari situs osu!. Periksa nama pengguna dan internetmu."),
    "osu! 아이디를 적고 새로 받기를 누르면 프로필이 나와요": (
        "Type your osu! username and press Refresh to show your profile", "Ketik nama pengguna osu! lalu tekan Muat ulang untuk menampilkan profil"),
    "보일 것": ("Shown", "Tampilkan"),
    "프로필": ("Profile", "Profil"),
    "비트맵": ("Beatmap", "Beatmap"),
    "PP 카운터": ("PP counter", "Penghitung PP"),
    "커버": ("Cover", "Sampul"),
    "제목": ("Title", "Judul"),
    "아티스트": ("Artist", "Artis"),
    "제작자": ("Mapper", "Mapper"),
    "난이도와 별": ("Difficulty ★", "Kesulitan ★"),
    "정확도": ("Accuracy", "Akurasi"),
    "콤보": ("Combo", "Kombo"),
    "플레이 배경": ("Gameplay background", "Latar permainan"),
    "플레이 뒤에 맵 영상 깔기 (없으면 사진)": ("Use the map's video (or photo)", "Pakai video map (atau fotonya)"),
    "어둡기 (dim)": ("Dim", "Keredupan"),
    "뒷배경": ("Reel background", "Latar reel"),
    "사진": ("Photo", "Foto"),
    "맵 영상": ("Map video", "Video map"),
    "플레이 영상": ("Gameplay", "Gameplay"),
    "영상이 없는 맵은 사진으로 깔아요": ("Maps without a video use their photo", "Map tanpa video memakai fotonya"),
    "흐림": ("Blur", "Blur"),
    "그림자": ("Shadow", "Bayangan"),
    "강조색": ("Accent color", "Warna aksen"),
    " 직접 고르기": (" Pick a color", " Pilih warna"),
    "자동": ("Auto", "Otomatis"),
    "맵 노트 색 가운데 가장 또렷한 색": ("The clearest of the map's note colors", "Warna not yang paling jelas di map"),
    "맵 배경": ("Map image", "Gambar map"),
    "맵 노트": ("Map notes", "Not map"),
    "난이도 표시는 난이도 색으로": ("Color difficulty label by star rating", "Warnai label kesulitan sesuai bintang"),
    "인포 창 바탕": ("Info panel background", "Latar panel info"),
    "인포 창 색": ("Info panel color", "Warna panel info"),
    " 색": (" Color", " Warna"),
    "진하기": ("Opacity", "Opasitas"),
    "소리와 페이드": ("Sound and fade", "Suara dan fade"),
    "크기": ("Volume", "Volume"),
    "처음": ("Start", "Awal"),
    "끝": ("End", "Akhir"),
    "초": (" s", " dtk"),
    "보기": ("View", "Tampilan"),
    "인스타에서 가려지는 곳": ("Areas hidden by Instagram", "Area yang tertutup tampilan Instagram"),
    "인스타 화면에서 가려지는 곳": ("Hidden by Instagram", "Tertutup tampilan Instagram"),
    "커버 (줄 안쪽이 프로필에 보이는 곳)": ("Cover (inside the lines = profile)", "Sampul (dalam garis = tampil di profil)"),
    "처음 모양으로": ("Reset look", "Reset tampilan"),
    "릴스 길이 {t}": ("Reel length {t}", "Durasi reel {t}"),
    "  (15분까지만 올릴 수 있어요)": ("  (15 minutes at most)", "  (maksimal 15 menit)"),
    "만드는 중… {n}%  (누르면 취소)": ("Making… {n}%  (click to cancel)", "Membuat… {n}%  (klik untuk membatalkan)"),
    "고른 곳 빼기": ("Remove selection", "Hapus yang dipilih"),
    "막대를 끌어서 고른 곳을 빼요 (Delete)": (
        "Removes the part you selected by dragging on the bar (Delete)",
        "Menghapus bagian yang kamu pilih dengan menyeret di bilah (Delete)"),
    "고른 곳만 남기기": ("Keep selection only", "Sisakan yang dipilih"),
    "막대를 끌면 구간을 고를 수 있어요": ("Drag on the bar to select a part", "Seret di bilah untuk memilih bagian"),
    "고른 길이 {n}초": ("Selected {n} s", "Dipilih {n} dtk"),
    "하이라이트만": ("Highlight only", "Highlight saja"),
    "레벨의 미리듣기 위치부터 이 길이만큼만 남겨요": (
        "Keeps only this length, from the level's preview point",
        "Hanya menyisakan durasi ini, mulai dari titik pratinjau level"),
    "곡 전체로": ("Full song", "Lagu penuh"),

    # 다른 녹화 영상으로 만들기
    "다른 녹화 영상으로 만들기": ("Make a reel from another recording", "Buat reel dari rekaman lain"),
    "녹화 영상": ("Recording", "Rekaman"),
    "영상": ("Videos", "Video"),
    "레벨 파일": ("Level file", "File level"),
    "레벨 파일 (ensz)": ("Level file (ensz)", "File level (ensz)"),
    "ENSO 레벨": ("ENSO level", "Level ENSO"),
    "고르기": ("Choose", "Pilih"),
    "플레이한 난이도": ("Difficulty you played", "Kesulitan yang kamu mainkan"),
    "판정 기록이 없는 영상이라 DP·정확도·콤보는 안 나와요.": (
        "This video has no hit data, so DP, accuracy and combo are not shown.",
        "Video ini tidak punya data hit, jadi DP, akurasi, dan kombo tidak muncul."),
    "편집 창 열기": ("Open editor", "Buka editor"),
    "준비하는 중…": ("Preparing…", "Menyiapkan…"),

    # 오류
    "영상 파일이 아니에요.": ("That isn't a video file.", "Itu bukan file video."),
    "레벨 파일을 읽지 못했어요.": ("Couldn't read the level file.", "Gagal membaca file level."),
    "불러오지 못했어요.": ("Couldn't load it.", "Gagal memuat."),
    "남은 구간이 없어요. 시작과 끝을 다시 골라 주세요.": (
        "There is nothing left in the reel. Pick the start and end again.",
        "Tidak ada bagian yang tersisa. Pilih lagi awal dan akhirnya."),
    "릴스는 15분까지만 올릴 수 있어요. 구간을 줄여 주세요.": (
        "Reels can be 15 minutes at most. Make it shorter.", "Reel maksimal 15 menit. Perpendek dulu."),
    "영상을 만들지 못했어요. ": ("Couldn't make the video. ", "Gagal membuat video. "),
    "소리를 읽지 못했어요: ": ("Couldn't read the sound: ", "Gagal membaca suara: "),
    "파일을 읽지 못했어요: ": ("Couldn't read the file: ", "Gagal membaca file: "),
    "ffmpeg 를 찾지 못했어요. 프로그램 폴더에 ffmpeg.exe 가 있어야 해요.": (
        "ffmpeg not found. ffmpeg.exe has to be in the program's folder.",
        "ffmpeg tidak ditemukan. ffmpeg.exe harus ada di folder program."),
    ".ensz 안에 .enso 채보가 없어요": ("There is no .enso chart in the .ensz", "Tidak ada chart .enso di dalam .ensz"),

    # 만든 파일 이름
    "릴스.mp4": ("reel.mp4", "reel.mp4"),
    "커버.jpg": ("cover.jpg", "sampul.jpg"),
    "소개글.txt": ("caption.txt", "caption.txt"),
}

# Qt 가 스스로 넣는 글 (색 고르는 창, 글 칸의 오른쪽 클릭): (한국어, 인도네시아어)
QT_TEXTS = {
    "OK": ("확인", "OK"),
    "Cancel": ("취소", "Batal"),
    "&Basic colors": ("기본 색", "Warna dasar"),
    "&Custom colors": ("내 색", "Warna kustom"),
    "&Add to Custom Colors": ("내 색에 넣기", "Tambah ke warna kustom"),
    "&Pick Screen Color": ("화면에서 색 고르기", "Ambil warna dari layar"),
    "Cursor at %1, %2\nPress ESC to cancel": ("커서 위치 %1, %2\nESC 를 누르면 취소", "Kursor di %1, %2\nTekan ESC untuk batal"),
    "Hu&e:": ("색상:", "Rona:"),
    "&Sat:": ("채도:", "Saturasi:"),
    "&Val:": ("명도:", "Kecerahan:"),
    "&Red:": ("빨강:", "Merah:"),
    "&Green:": ("초록:", "Hijau:"),
    "Bl&ue:": ("파랑:", "Biru:"),
    "&Undo": ("실행 취소", "Urungkan"),
    "&Redo": ("다시 실행", "Ulangi"),
    "Cu&t": ("잘라내기", "Potong"),
    "&Copy": ("복사", "Salin"),
    "&Paste": ("붙여넣기", "Tempel"),
    "Delete": ("삭제", "Hapus"),
    "Select All": ("모두 선택", "Pilih semua"),
    "&Select All": ("모두 선택", "Pilih semua"),
    "&Step up": ("한 칸 올리기", "Naikkan"),
    "Step &down": ("한 칸 내리기", "Turunkan"),
}


def use(code: str) -> None:
    global _now
    _now = code if code in LANGS else "ko"


def now() -> str:
    return _now


def tr(text: str, **kw) -> str:
    """지금 언어의 글. {이름} 자리에는 kw 를 넣는다."""
    out = text if _now == "ko" else TEXTS.get(text, (text, text))[_now == "id"]
    return out.format(**kw) if kw else out


def tr_error(e) -> str:
    """오류 글: 아는 말로 시작하면 그 부분만 바꾸고, 뒤에 붙은 자세한 내용은 그대로 둔다."""
    text = str(e)
    known = max((k for k in TEXTS if text.startswith(k)), key=len, default="")
    return tr(known) + text[len(known):]


def tr_qt(text: str) -> str | None:
    """Qt 가 스스로 넣는 글. 모르는 글이면 None (Qt 의 영어 그대로)."""
    found = QT_TEXTS.get(text)
    return found[_now == "id"] if found and _now != "en" else None
