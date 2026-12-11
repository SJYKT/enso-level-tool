# ENSO Level Tool

[한국어](README.md) | [English](README.en.md) | **Bahasa Indonesia**

Aplikasi Windows untuk membuat level (.ensz) game ritme **ENSO** sambil mengatur timing di editor osu!.
Not di **kolom 1 (paling kiri)** pada map osu!mania dipakai sebagai timing ENSO, lalu bentuknya kamu atur di editor level ENSO.
Map osu! standard, taiko, dan catch juga bisa: circle dan awal slider menjadi timing (pantulan dan ujung slider bisa ikut lewat Pengaturan), spinner dilewati.

Tampilan aplikasinya berbahasa Korea.

## Unduh

Unduh `ENSO-Level-Tool-win64.zip` dari [Releases](../../releases), ekstrak, lalu jalankan `ENSO Level Tool.exe`.
Saat pertama kali dibuka, atur folder simpan dan nama mapper di tab **설정 (Pengaturan)**.

## Tab

| Tab | Masukan | Fungsinya |
| --- | --- | --- |
| 1. 새 레벨 (Level baru) | Beatmap osu! (.olz/.osz), mp4, atau file audio | Mengambil judul, gambar, dan audio. Kolom yang tidak ada di osu! (warna, nilai kesulitan, dll.) ditandai kuning supaya bisa dicek sebelum level dibuat |
| 2. 레벨 수정 (Edit level) | File .ensz yang sudah ada (+ .olz, opsional) | Mengubah judul, gambar, nilai, nama dan **urutan** kesulitan, warna bentuk sebanyak apa pun, posisi akhir lagu; menambah atau menghapus video (sinkronisasi dicek otomatis); **menggabungkan** kesulitan dari level lain dan **memisahkan** kesulitan |
| 3. 한 번에 만들기 (Sekaligus) | Beatmap osu! standard (.olz/.osz) | Cek info level → bentuk otomatis per kesulitan → ekspor, semua di satu tab. Slider jadi long note |
| 4. 채보 넣기 (Masukkan chart) | .ensz + .olz yang sudah diedit di osu! | Memasukkan timing kolom 1 per kesulitan; bentuk yang timingnya hanya sedikit berubah tetap dipertahankan |
| 5. 도형 (Bentuk) | Gambar sendiri, atau ambil dari .ensz/.enso | Simpan bentuk kustom favorit, buat variasi (balik/putar/urutan terbalik), overlay yang selalu di atas ENSO |
| 6. 배속 (Kecepatan) | .ensz yang ada | Menambah tingkat kesulitan kecepatan seperti 1.2x atau 0.8x di level yang sama (audio, video, dan chart; pilih pitch untuk tiap kecepatan) |
| 7. 자동 도형 (Bentuk otomatis) | .ensz yang ada | Menempatkan bentuk pada not yang belum punya bentuk mengikuti statistik map yang bagus (stream cepat jadi ㅡ, belajar gaya, pratinjau, acak ulang, kunci) |
| 8. 설정 (Pengaturan) | | Folder simpan, nama mapper, nilai bawaan, ukuran video maksimum |

Setiap hasil ekspor disimpan di `folder simpan/Judul_YYYY-MM-DD_HHmm/` berisi `.ensz` (untuk game), `.olz` (untuk diedit di osu!),
dan audio (untuk mengedit video). Ketiganya memakai file audio yang sama persis, jadi timing dan video tidak bergeser.

## Alur kerja

1. Buat level di **Level baru**.
2. Buka `.olz` hasil ekspor di osu! lazer, taruh timing di kolom 1, lalu ekspor untuk diedit (.olz).
3. Di **Masukkan chart**, pilih `.ensz` hasil ekspor dan `.olz` yang baru disimpan.
4. Buka `.ensz` yang baru di editor level ENSO, atur bentuknya, lalu ekspor. Bentuk favorit bisa dipasang lewat overlay di tab **Bentuk**.
   Setelah ekspor, impor lagi .ensz itu lewat **Impor** di layar utama game, kalau tidak daftar level game tetap memakai salinan lama.
5. Untuk video, letakkan audio hasil ekspor di detik 0 pada timeline editor video, ekspor mp4 **beserta suaranya**, lalu tambahkan di **Edit level**.

## Menggabungkan dan memisahkan kesulitan (tab Edit level)

- **다른 레벨에서 난이도 가져오기… (Ambil kesulitan dari level lain)**: menambahkan kesulitan dari file .ensz lain (bisa beberapa sekaligus) ke level yang sedang dibuka.
  Info level (judul, latar, video, warna, BPM) dan audio diambil dari level yang dibuka. Kesulitan yang diambil masuk ke bawah tabel; atur urutan dengan ▲▼ lalu ekspor.
  - Nama yang bentrok diberi saran seperti `hard_2` (bisa diubah).
  - Jika file audionya berbeda, alat membandingkan kedua suara dan menggeser not, dead zone, dan flicker sesuai selisihnya. Jika tampaknya lagu lain, muncul peringatan.
  - Kesulitan yang punya audio sendiri (kesulitan kecepatan) membawa audionya juga.
- **난이도 나누기… (Pisahkan kesulitan)**: menyimpan setiap kesulitan yang dipilih sebagai level sendiri (`folder simpan/Judul_나누기_tanggal/Judul [kesulitan].ensz` + .olz).
  Level hasil pisah memakai judul yang sama, jadi jika diimpor ke game satu per satu akan saling menimpa. Edit di editor lalu gabungkan kembali.

## Overlay bentuk

1. Di tab **Bentuk**, gambar bentuk (urutan titik = urutan not) atau ambil bentuk dari .ensz/.enso yang sudah ada.
   Bentuk terbuka: N titik = N-1 not (titik terakhir adalah ekor). Bentuk tertutup: N titik = N not.
2. **Kalibrasi**: di editor ENSO, atur bentuk di inspector ke Custom, pilih 3 not, lalu tekan D untuk membuka panel bentuk kustom.
   Arahkan mouse ke sudut kiri atas dan kanan bawah area gambar, kotak centang 'closed', dan tombol konfirmasi, tekan F8 di tiap titik.
3. **Overlay ON** membuka jendela yang selalu di atas. Pilih not di ENSO lalu klik bentuk di overlay:
   program menekan D, mengklik titik-titiknya di panel bentuk kustom, lalu mengonfirmasi.
- Kalibrasi ulang setelah mengubah ukuran jendela ENSO. Bentuk disimpan di `%APPDATA%\ENSO Level Tool\shapes.json`.

## Tingkat kesulitan kecepatan

- Nama tingkat kesulitan menjadi `nama_1.2x`, dengan `audio_1.2x.mp3` (`_nc` jika pitch berubah) dan `video_1.2x.ogv`.
  ENSO membaca lagu dan video tiap tingkat kesulitan secara terpisah.
- Waktu dan durasi not, bentuk, dead zone, dan flicker, awal preview, serta beat0 dibagi dengan kecepatan; BPM dikalikan. Bentuk dan nilai HP/penilaian tetap.
- Saat ekspor, editor level ENSO menulis lagu yang sama ke semua tingkat kesulitan. Jika level yang berisi tingkat kecepatan diekspor ulang dari editor,
  buka .ensz itu di tab **Kecepatan** dan ekspor lagi; tingkat kecepatan dibuat ulang dari tingkat dasarnya.

## Bentuk otomatis

- **Sekaligus (tab 3)**: circle menjadi not dan slider menjadi long note ENSO. Long note punya not di awal slider, tiap tick (SliderTickRate), tiap pantulan, dan ujung,
  lalu bolak-balik di satu garis (ㅡ ㅣ ↘ ↙) dengan `spam = jumlah not`, format yang sama dengan editor saat bentuk garis diulang.
- **Not berkelompok**: not yang lebih rapat dari sekitarnya menjadi satu bentuk dengan jumlah not yang sama.
  2 → keluarga L, 3 → △ ▽ Z (U/∩ jarang), 4 → □, M, atau long note (atau dua L kalau tidak terlalu cepat), 5 → bintang atau zigzag5,
  6 → bintang enam atau segi enam (atau 3+3), 7+ → stream ㅡ atau potongan 4 dan 3. ▽, M, bintang, zigzag5, bintang enam, dan segi enam juga ditambahkan ke bentukmu di tab 5.
- **Not berkelompok sebelum slider** (tab 3, aktif secara bawaan): tiap kesulitan punya "jarak kelompok", yaitu jarak yang paling sering di dalam not berkelompok.
  Slider yang semua titiknya serapat itu menjadi bentuk dengan jumlah not yang sama (bersama not di sekitarnya), bukan long note.
  Kalau awal (ujung) slider serapat itu dengan not sebelum (sesudah)nya, titik itu (dan tick yang serapat itu) dipotong masuk ke bentuk kelompok; sisa 2 titik atau lebih tetap long note, dan kalau sisa 1 titik menjadi ㅡ, ㅣ, atau diagonal 1 not.
  Not berkelompok (2 sampai 6) tidak pernah diambil build-up atau penutup ㅡ, jadi 3 not berkelompok selalu menjadi satu bentuk 3 not.
- **슬라이더를 도형으로** (slider jadi bentuk, penggeser di tab 3, 0 sampai 100%, bawaan 30%): di bagian yang penuh slider (3+ long note di antara 6 kelompok sekitar),
  sebagian long note menjadi bentuk dengan jumlah not yang sama (3 titik △ ▽ Z, 4 titik □ M …). Slider yang beruntun lebih sering diubah; 7+ titik tetap long note.
- **Stream jadi long note**: pilih baris stream lalu tekan **이 연타 구간 롱노트로 / ㅡ로** untuk menjadikan build-up, stream, dan penutup satu long note (garis bolak-balik, `spam = jumlah not`).
  **모든 연타 롱노트로 / ㅡ로** mengubah semua bagian sekaligus. Bagian lain tetap, dan acak ulang tetap mempertahankan long note.
- **모인 3개는 △ ▽ Z S만** (aktif secara bawaan): 3 not berkelompok tidak memakai U, ∩, atau bentukmu sendiri. S adalah Z yang dicerminkan kiri-kanan dan juga ditambahkan ke bentukmu di tab 5. Jika aktif, bentuk 3 not di bagian cepat (setengah ketukan atau lebih cepat) juga tidak memakai U atau ∩ (v0.6.8).
- **Stream hanya satu jarak** (v0.6.6): bagian stream dipotong di tempat jaraknya berubah lebih dari 15%. 7+ not dengan jarak sama menjadi bagian ㅡ sendiri; 6 atau kurang menjadi bentuk not berkelompok.
  Build-up dan penutup hanya mengambil not dengan jarak yang sama dengan jarak masuk (keluar) stream, dan kalau lebih lambat dari stream, kotak **(느리면 도형)** (aktif secara bawaan) menjadikannya satu bentuk dengan jumlah not yang sama.
  Stream jadi long note juga hanya bagian stream dengan jarak yang sama.
- **Hanya jarak yang sama** (v0.6.7): semua not dipotong dulu di tempat jaraknya berubah lebih dari 25%. Not di antara dua jarak ikut sisi yang lebih rapat
  (218 218 109 109 → L + segitiga). Tidak ada bentuk yang melewati potongan, jadi jarak di dalam satu bentuk selalu sama. Tiap potongan ditentukan dengan urutan: ① not berkelompok ② stream ㅡ ③ build-up/penutup ④ sisanya.
  Long note slider juga dipotong di tempat jaraknya berubah (sisa 1 titik menjadi garis 1 not). **전체 다시 뽑기** (acak ulang semua) juga memilih ulang slider mana yang menjadi bentuk.
- **Slider ikut potongan jarak yang sama** (v0.6.8): potongan dibuat dengan titik slider ikut dihitung, jadi slider yang lebih lebar dari not di sekitarnya (mis. slider 1 ketukan di ritme 1/2 ketukan) tidak dijadikan long note.
  Titiknya dikelompokkan dengan tetangga berjarak sama, dan potongan not berkelompok yang dilewati slider menjadi satu bentuk.
- **Aturan jarak per tingkat kesulitan** (v0.6.8, selalu aktif): jarak yang paling sering muncul di tiap tingkat (isi stream tidak dihitung, toleransi 12%) menjadi jarak utama.
  Jarak yang lebih dari 25% **lebih cepat** tidak pernah dipotong menjadi not tunggal ㅡ/ㅣ: not-not itu selalu masuk satu bentuk (2–6) atau long note (7+).
  Jarak yang lebih dari 25% **lebih lambat** selalu dipotong: tidak ada bentuk atau long note yang melewatinya (slider lambat menjadi not tunggal).
- **Stream menjadi long note secara bawaan** (v0.6.8): stream cepat 7+ not menjadi satu long note ㅡ/ㅣ/diagonal. **이 연타 구간 롱노트로 / ㅡ로** mengembalikan satu bagian ke not tunggal ㅡ.
- **Stream ㅡ / build-up / penutup** bisa dinyalakan atau dimatikan masing-masing, dan **이 연타 구간 ㅡ 끄기/켜기** mengubah satu bagian stream.
- **소개 글** (teks perkenalan): membuat format Map Name / Mapped By / BPM / Length / Difficulty lalu menyalinnya. Ada di tab 2, 3, dan 7.
  Tingkat kesulitan memakai urutan dan nama yang sama dengan daftar di game (mis. sj's_insane → Sj's Insane), dan bintang memakai dua angka desimal seperti di game (v0.7.0).
- Gaya bawaan diambil dari 6 map ENSO yang bagus (1.246 bentuk): peluang bentuk berakhir di tiap jarak, jumlah not per bentuk
  (1 sekitar 46%, 2 23%, 3 18%, 4 12%), frekuensi bentuk per jumlah not, dan seberapa sering bentuk yang sama muncul berturut-turut (sekitar 16%).
- Jarak not di dalam satu bentuk minimal sekitar 100ms. Slider **편하게↔빡세게** (mudah↔sulit) mengubah batas kecepatan mouse (1,6 sampai 3,0 px/ms),
  jarak minimal itu, dan porsi belokan tajam. Bagian yang terlalu cepat atau padat ditandai ⚠.
- **Stream yang sangat cepat** (7 not atau lebih) menjadi bentuk ㅡ 1 not, digambar dengan menggeser mouse ke satu arah sambil menekan Z berulang.
  2 sampai 3 not sebelum stream diberi ㅡ sebagai build-up dan 2 not sesudahnya ㅡ sebagai penutup, jadi awal dan akhir stream terlihat. Matikan opsinya untuk memakai bentuk biasa.
- Triplet cepat memakai bentuk yang mengalir seperti segitiga dan Z; ritme yang berulang memakai bentuk yang sama.
- **쓸 도형·비율 고르기…** (pilih bentuk dan bobot, v0.6.9): menampilkan bentuk bawaan game dan bentukmu dari tab 5. Hanya bentuk yang dicentang yang dipakai, dan tiap bentuk punya bobot (bawaan 1, 0,1–3). Dengan 0,1 sebuah bentuk muncul sekitar sepersepuluh kalinya.
  Bentuk rekomendasi seperti ▽ atau bintang enam hanya dipakai selama ada di bentukmu di tab 5. Jika semua bentuk dengan jumlah not tertentu dimatikan, kelompok itu dipecah ke jumlah yang bisa dipakai (mis. 6 → 3+3). Pilihan disimpan dan dipakai bersama tab 3 dan 7.
  Centang kotak varian untuk menampilkan varian balik/putar juga. Long note mengikuti garis yang dicentang (ㅡ ㅣ ↘ ↙) dan bobotnya.
- **스타일 배우기** (belajar gaya): pilih map milikmu (.ensz, boleh beberapa) dan penempatan berikutnya mengikuti statistiknya.
  Sampel kecil dicampur dengan gaya bawaan. **기본 스타일로** mengembalikan ke gaya bawaan.
- **Beberapa tingkat kesulitan**: pilih kesulitan, tempatkan otomatis, tekan **이 난이도 저장** (simpan kesulitan ini), pilih kesulitan lain (tabel dikosongkan), tempatkan dan simpan lagi,
  lalu tekan **출력** (ekspor) sekali untuk memasukkan semua kesulitan yang disimpan ke satu .ensz. **저장 취소** (batal simpan) mengembalikan kesulitan itu seperti semula.
- **Catatan**: saat editor level ENSO membuka .ensz, bentuk kustom dengan 1 sampai 4 not diubah menjadi bentuk bawaan
  (4 not → □, 3 → U kecuali ada yang cocok, 2 → L, 1 → ㅡ/ㅣ). Game membaca titik di file apa adanya,
  jadi masukkan .ensz hasil ekspor langsung lewat **Impor** di game.
- **도형 복구** (pulihkan bentuk, tab 5): kalau editor sudah mengubahnya, pilih .ensz sebelum masuk editor dan .ensz hasil ekspor editor.
  Hanya bentuk yang diubah editor secara otomatis yang dikembalikan ke bentuk kustom, di folder baru. Bentuk yang kamu ubah sendiri di editor atau yang timingnya bergeser tetap apa adanya.

## Perlu diketahui

- Timing yang belum punya bentuk disimpan sebagai `[[solo_N]]`. Editor ENSO bisa membukanya, tetapi fitur impor level di game menolaknya karena belum lengkap.
- ENSO memutar musik dan video bersamaan dari detik 0 dan tidak punya pengaturan offset video, jadi frame pertama video harus pas dengan detik 0 audio.
  Saat video ditambahkan, aplikasi membandingkan suara mp4 dengan audio level, lalu memotong bagian awal atau menambah layar hitam untuk menyamakannya.
- Video diubah ke Theora (.ogv, tanpa suara). Video di atas 1080p/60fps akan diperkecil (bisa diatur).
- Jika nama mapper mengandung `enso`, game akan menolak level tersebut.
- **Urutan tingkat kesulitan** (v0.7.0): game menampilkan tingkat kesulitan sesuai urutan nama file .enso. Atur urutannya dengan ▲ / ▼ di tab 2,
  lalu aplikasi menambahkan `_` secukupnya di depan nama file. Game mengubah `_` menjadi spasi dan membuang spasi di depan, jadi tidak terlihat di layar.
  Ekspor dari editor ENSO meringkas `_` sehingga urutannya bisa hilang; atur lagi di tab 2 setelahnya. Nama yang diawali angka atau simbol tidak bisa diurutkan.
- **Warna bentuk**: jumlah warna tidak dibatasi (di aplikasi sampai 12). Bentuk memakai warna itu bergiliran.

## Pengembangan

```
pip install -r requirements.txt pytest
python -m pytest
python -m enso_tool        # menjalankan GUI (ffmpeg harus ada di PATH)
```

Push ke `main` membuat GitHub Actions menjalankan tes, membangun exe Windows, dan menerbitkannya ke Releases sesuai versi di `enso_tool/__init__.py`. Naikkan versinya untuk menerbitkan rilis baru.
