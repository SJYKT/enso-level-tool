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
| 4. 설정 (Pengaturan) | | Folder simpan, nama mapper, nilai bawaan, ukuran video maksimum |

Setiap hasil ekspor disimpan di `folder simpan/Judul_YYYY-MM-DD_HHmm/` berisi `.ensz` (untuk game), `.olz` (untuk diedit di osu!),
dan audio (untuk mengedit video). Ketiganya memakai file audio yang sama persis, jadi timing dan video tidak bergeser.

## Alur kerja

1. Buat level di **Level baru**.
2. Buka `.olz` hasil ekspor di osu! lazer, taruh timing di kolom 1, lalu ekspor untuk diedit (.olz).
3. Di **Masukkan chart**, pilih `.ensz` hasil ekspor dan `.olz` yang baru disimpan.
4. Buka `.ensz` yang baru di editor level ENSO, atur bentuknya, lalu ekspor.
5. Untuk video, letakkan audio hasil ekspor di detik 0 pada timeline editor video, ekspor mp4 **beserta suaranya**, lalu tambahkan di **Edit level**.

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
