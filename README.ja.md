# ffmpeg-macos-build

[English](README.md)

[analyze-loudness](https://github.com/semnil/analyze-loudness) と [analyze-spectrum](https://github.com/semnil/analyze-spectrum) の macOS 版に入れる `ffmpeg` と `ffprobe` を、Apple Silicon の macOS 向けにソースからビルドするリポジトリ。

## ビルドに入るもの

| 部品 | ライセンス | 使い道 |
|---|---|---|
| [FFmpeg](https://ffmpeg.org/) | LGPL 2.1 以降 | 解析 (`ebur128`、デコード、リサンプル) |
| [libopus](https://opus-codec.org/) | BSD 3-Clause | yt-dlp が音声を取り出すときに使う Opus のエンコーダー |
| [dav1d](https://code.videolan.org/videolan/dav1d) | BSD 2-Clause | AV1 の映像のデコード (FFmpeg 自身の AV1 のデコーダーはハードウェアの支援があるときしか動かず、このビルドはそれを入れない) |

`sources.json` が、それぞれのソースの tar ファイルの版・URL・SHA256 を固定する。ビルドは次のとおり。

- libopus と dav1d を静的にリンクし、ほかは何も自動で探さない (`--disable-autodetect`)。そのため、バイナリがつながるのは macOS に最初から入っているライブラリだけになる
- GPL の部品を入れないので、FFmpeg のライセンスは LGPL 2.1 以降になる
- macOS 11.0 以降を対象にビルドする (`MACOSX_DEPLOYMENT_TARGET=11.0`)。analyze の 2 つのアプリが対応する一番古い macOS に合わせる

## リリース

リリース `v<ffmpeg の版>-<n>` には次のものが入る。

- `ffmpeg.zip` と `ffprobe.zip` (それぞれバイナリが 1 つ)。それぞれの隣に `.sha256` (sha256sum の形式)
- バイナリを作った 3 つのソースの tar ファイル
- `BUILD-INFO.txt`: ソースとその SHA256、コンパイラー、設定 (`ffmpeg -version`)、バイナリの SHA256

リリースのソースの tar ファイルと、リリースのタグの時点のビルドスクリプトが、バイナリに対応するソースの全体になる。

## ビルドのしかた

Xcode のコマンドラインツールと Python 3.12 以降がある Apple Silicon の macOS で行う。最初のコマンドの `python3` は、`python3 --version` が 3.12 以降のときだけそのまま使い、そうでなければ、入れてある Python 3.12 以降のコマンド名か絶対パスに置き換える (コマンドラインツールの `/usr/bin/python3` は 3.9 で、固定したビルドの道具を入れられない)。

```sh
python3 -m venv .venv
.venv/bin/pip install --require-hashes -r requirements.txt
.venv/bin/python build.py
.venv/bin/python check.py
```

`build.py` は、ソースを `work/` に取ってきてそこでビルドし、リリースのファイルを `dist/` に書く。`check.py` はバイナリを確かめる: つながるライブラリ、動く一番古い macOS、版とライセンス、音量の測定、Opus のエンコーダー、AV1 のデコード。

## ワークフロー

| ワークフロー | いつ | 何を |
|---|---|---|
| `build.yml` | push と pull request のたび、手動 | `macos-15` でビルドして確かめ、`dist/` を artifact に残す |
| `release.yml` | タグ `v*` の push | ビルドして確かめ、`dist/` を下書きのリリースに置く。公開は人が行う |
| `upstream.yml` | 毎日、手動 | FFmpeg・libopus・dav1d に `sources.json` より新しいリリースがあると失敗する |

## ライセンス

このリポジトリのスクリプトは [MIT License](LICENSE)。バイナリは、上の部品のライセンスに従う。
