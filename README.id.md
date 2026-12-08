# ENSO Level Tool

[한국어](README.md) | [English](README.en.md) | **Bahasa Indonesia**

Aplikasi Windows untuk membuat level (.ensz) game ritme **ENSO** sambil mengatur timing di editor osu!.
Not di **kolom 1 (paling kiri)** pada map osu!mania dipakai sebagai timing ENSO, lalu bentuknya kamu atur di editor level ENSO.

Tampilan aplikasinya berbahasa Korea.

## Unduh

Unduh `ENSO-Level-Tool-win64.zip` dari [Releases](../../releases), ekstrak, lalu jalankan `ENSO Level Tool.exe`.
Saat pertama kali dibuka, atur folder simpan dan nama mapper di tab **설정 (Pengaturan)**.

## Tab

| Tab | Masukan | Fungsinya |
| --- | --- | --- |
| 1. 새 레벨 (Level baru) | Beatmap osu! (.olz/.osz), mp4, atau file audio | Mengambil judul, gambar, dan audio. Kolom yang tidak ada di osu! (warna, nilai kesulitan, dll.) ditandai kuning supaya bisa dicek sebelum level dibuat |
| 2. 레벨 수정 (Edit level) | File .ensz yang sudah ada (+ .olz, opsional) | Mengubah judul, gambar, nilai dan nama kesulitan; menambah atau menghapus video (sinkronisasi dicek otomatis) |
| 3. 채보 넣기 (Masukkan chart) | .ensz + .olz yang sudah diedit di osu! | Memasukkan timing kolom 1 per kesulitan; bentuk yang timingnya hanya sedikit berubah tetap dipertahankan |
| 4. 도형 (Bentuk) | Gambar sendiri, atau ambil dari .ensz/.enso | Simpan bentuk kustom favorit, buat variasi (balik/putar/urutan terbalik), overlay yang selalu di atas ENSO |
| 5. 배속 (Kecepatan) | .ensz yang ada | Menambah tingkat kesulitan kecepatan seperti 1.2x atau 0.8x di level yang sama (audio, video, dan chart; pilih pitch untuk tiap kecepatan) |
| 6. 자동 도형 (Bentuk otomatis) | .ensz yang ada | Menempatkan bentuk pada not yang belum punya bentuk (memperhatikan kecepatan, sudut, alur, dan pengulangan; pratinjau, acak ulang, kunci) |
| 7. 설정 (Pengaturan) | | Folder simpan, nama mapper, nilai bawaan, ukuran video maksimum |

Setiap hasil ekspor disimpan di `folder simpan/Judul_YYYY-MM-DD_HHmm/` berisi `.ensz` (untuk game), `.olz` (untuk diedit di osu!),
dan audio (untuk mengedit video). Ketiganya memakai file audio yang sama persis, jadi timing dan video tidak bergeser.

## Alur kerja

1. Buat level di **Level baru**.
2. Buka `.olz` hasil ekspor di osu! lazer, taruh timing di kolom 1, lalu ekspor untuk diedit (.olz).
3. Di **Masukkan chart**, pilih `.ensz` hasil ekspor dan `.olz` yang baru disimpan.
4. Buka `.ensz` yang baru di editor level ENSO, atur bentuknya, lalu ekspor. Bentuk favorit bisa dipasang lewat overlay di tab **Bentuk**.
   Setelah ekspor, impor lagi .ensz itu lewat **Impor** di layar utama game, kalau tidak daftar level game tetap memakai salinan lama.
5. Untuk video, letakkan audio hasil ekspor di detik 0 pada timeline editor video, ekspor mp4 **beserta suaranya**, lalu tambahkan di **Edit level**.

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

- Not dikelompokkan berdasarkan jarak dan ketukan kuat (1 sampai 6 per bentuk), lalu bentuk dinilai dari kecepatan mouse, sudut belokan, alur dari bentuk sebelumnya, pergeseran kursor, dan pengulangan.
- Triplet cepat memakai bentuk yang mengalir seperti segitiga dan Z; ritme yang berulang memakai bentuk yang sama.
- **Catatan**: saat editor level ENSO membuka .ensz, bentuk kustom dengan 1 sampai 4 not diubah menjadi bentuk bawaan terdekat. Gameplay memakainya apa adanya,
  jadi masukkan .ensz hasil ekspor lewat **Impor** di game, jangan dibuka lagi di editor.

## Perlu diketahui

- Timing yang belum punya bentuk disimpan sebagai `[[solo_N]]`. Editor ENSO bisa membukanya, tetapi fitur impor level di game menolaknya karena belum lengkap.
- ENSO memutar musik dan video bersamaan dari detik 0 dan tidak punya pengaturan offset video, jadi frame pertama video harus pas dengan detik 0 audio.
  Saat video ditambahkan, aplikasi membandingkan suara mp4 dengan audio level, lalu memotong bagian awal atau menambah layar hitam untuk menyamakannya.
- Video diubah ke Theora (.ogv, tanpa suara). Video di atas 1080p/60fps akan diperkecil (bisa diatur).
- Jika nama mapper mengandung `enso`, game akan menolak level tersebut.

## Pengembangan

```
pip install -r requirements.txt pytest
python -m pytest
python -m enso_tool        # menjalankan GUI (ffmpeg harus ada di PATH)
```

Push ke `main` membuat GitHub Actions menjalankan tes, membangun exe Windows, dan menerbitkannya ke Releases sesuai versi di `enso_tool/__init__.py`. Naikkan versinya untuk menerbitkan rilis baru.
