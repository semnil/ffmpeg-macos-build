# ffmpeg-macos-build

[English](README.md)

[analyze-loudness](https://github.com/semnil/analyze-loudness) と [analyze-spectrum](https://github.com/semnil/analyze-spectrum) の macOS 版に入れる `ffmpeg` と `ffprobe` を、Apple Silicon の macOS 向けにソースからビルドするリポジトリ。

## ビルドに入るもの

| 部品 | ライセンス | 使い道 |
|---|---|---|
| [FFmpeg](https://ffmpeg.org/) | LGPL 2.1 以降 | 解析 (`ebur128`、デコード、リサンプル) |
| [libopus](https://opus-codec.org/) | BSD 3-Clause | yt-dlp が音声を取り出すときに使う Opus のエンコーダー |
| [dav1d](https://code.videolan.org/videolan/dav1d) | BSD 2-Clause | AV1 の映像のデコード (FFmpeg 自身の AV1 のデコーダーはハードウェアの支援があるときしか動かず、このビルドはそれを入れない) |

FFmpeg は macOS が `/usr/lib` に用意する zlib と libxml2 を動的にリンクする。解析アプリでローカルの DASH (Dynamic Adaptive Streaming over HTTP) ファイルを開くと、FFmpeg は libxml2 を使って、音声などの分割データの情報を記した `.mpd` ファイルを読む。どちらのライブラリーも配布物には含めない。

ビルドに使うファイルは `sources.json` で指定する。

- FFmpeg と dav1d の配布アーカイブについては、版、URL、SHA256 チェックサムを記録する。
- libopus については、署名付きの Git リリースタグ、そのタグのオブジェクトとコミット、コミットが指定する深層ニューラルネットワーク (DNN) のモデルデータの URL と SHA256 チェックサムを記録する。

libopus は指定したコミットから Meson でビルドする。配布アーカイブ内の `configure` などの自動生成ファイルは署名の対象に含まれない。

ビルドの設定は次のとおり。

- libopus と dav1d を静的にリンクし、zlib と libxml2 は macOS のものを使い、ほかは何も自動で探さない (`--disable-autodetect`)。そのため、バイナリーがつながるのは macOS に最初から入っているライブラリーだけになる (macOS の SDK には libxml2 の pkg-config のファイルが無いので、`build.py` が FFmpeg の `configure` のために `work/prefix` に書く)
- GPL の部品を入れないので、FFmpeg のライセンスは LGPL 2.1 以降になる
- macOS 11.0 以降を対象にビルドする (`MACOSX_DEPLOYMENT_TARGET=11.0`)。analyze の 2 つのアプリが対応する一番古い macOS に合わせる

## リリース

リリース `v<ffmpeg の版>-<n>` には次のものが入る。

- `ffmpeg.zip` と `ffprobe.zip` (それぞれバイナリーが 1 つ)。それぞれの隣に `.sha256` (sha256sum の形式)
- バイナリーを作ったソースのツリー: FFmpeg と dav1d のリリースの tar ファイルと、libopus の commit を `git archive` した `opus-<版>-<commit>.tar.gz`
- `BUILD-INFO.txt`: ソース (その SHA256 と、libopus のタグと commit)、コンパイラー、設定 (`ffmpeg -version`)、バイナリーの SHA256。libopus の DNN のモデルのデータの URL と SHA256 も書く。libopus の meson のビルドはこのデータがあることを求めるが、コンパイルするファイルはどれもこれを読まない (DNN の機能は切ったまま) ので、リリースには置かない
- `NOTICES.txt` とその `.sha256`: バイナリーに入った libopus と dav1d のコードの著作権表示とライセンス。ライブラリーごとに、`COPYING` の全文と、ファイルごとの表示を並べる。これらの BSD のライセンスは、バイナリーを配るときに、それぞれの著作権表示を添えることを求める。また、多くのソースファイルは、ライブラリーの `COPYING` とは別の著作権表示を持つ。`notices.py` が、ビルドがコンパイルしたファイル (ソースと、それが読み込むヘッダー。それぞれのライブラリーの ninja が記録したもの) のコメントから集める

リリースのソースのツリーと、リリースのタグの時点のビルドスクリプトが、バイナリーに対応するソースの全体になる。

## ビルドのしかた

Xcode のコマンドラインツールと Python 3.12 以降がある Apple Silicon の macOS で行う。最初のコマンドの `python3` は、`python3 --version` が 3.12 以降のときだけそのまま使い、そうでなければ、入れてある Python 3.12 以降のコマンド名か絶対パスに置き換える (コマンドラインツールの `/usr/bin/python3` は 3.9 で、固定したビルドの道具を入れられない)。

```sh
python3 -m venv .venv
.venv/bin/pip install --require-hashes -r requirements.txt
.venv/bin/python build.py
.venv/bin/python check.py
```

`build.py` は、ソースを `work/` に取ってきてそこでビルドし、リリースのファイルを `dist/` に書く。`check.py` はバイナリーを確かめる: つながるライブラリー、対象とする一番古い macOS、版とライセンス、音量の測定、Opus のエンコーダー、ローカルの DASH の `.mpd` の読み取り、AV1 のデコード、`NOTICES.txt` が `notices.py` がビルドから集めたものと同じであること。

## ワークフロー

| ワークフロー | いつ | 何を |
|---|---|---|
| `upstream.yml` | `repository_dispatch` のイベント `check-upstream`、main での手動 | `sources.json` より新しい FFmpeg・libopus・dav1d のリリースを、署名で確かめて `sources.json` に書き (`check_upstream.py --update`)、GitHub App のトークンで pull request を作り、自動マージを有効にする |
| `dependabot-auto-merge.yml` | pull request のたび | Dependabot が作成した署名検証済みの単一コミットで、GitHub Actions または Python の依存関係をパッチ版かマイナー版に更新するときだけ自動マージを有効にする。他の作成者の設定は変更しない |
| `workflow-checks-test.yml` | 依存更新の設定や検査を変更する pull request | 更新対象と実行時刻を確かめ、自動マージの判定をテストする |
| `build.yml` | push と pull request のたび、手動 | `macos-15` でビルドして確かめ、`dist/` を artifact に残す。main の ruleset がこれを必須にするので、自動マージはこれを待つ |
| `release.yml` | main への `sources.json` の push、タグ `v*` の push | ビルドして確かめ、`dist/` を下書きのリリースに置く: push した commit に次の `v<ffmpeg の版>-<n>`、またはその push したタグ。リポジトリの持ち主を担当者にした issue `Publish the draft release <タグ>` を作り、GitHub が持ち主に通知する。下書きの公開は人が行う |
| `published.yml` | リリースの公開 | `release.yml` がそのリリースのために作った issue を閉じる |

FFmpeg・libopus・dav1d のリリースは、人の手なしで下書きのリリースまで進む。下書きの公開は、どれも人が行う。libopus は tar ファイルではなくリリースのタグに署名するので、`check_upstream.py` は、タグの署名が `keys/opus.asc` の鍵のものであること、署名されたタグがその版とその commit を名指すこと、モデルのデータがその commit の `autogen.sh` に書かれた SHA256 と一致することを確かめる。`sources.json` 以外の変更は、タグを push してリリースする。同じ commit かタグで `release.yml` をもう一度走らせても、リリースを消したり置き換えたりはしない。前の回がファイルの一部しか置かずに止まった下書きがあると失敗するので、人がその下書きを消してから走らせ直す。

`keys/videolan.asc` の dav1d の署名の鍵は、2026-08-01 に期限が切れた 1024 ビットの DSA の鍵。gpg は、この鍵の署名を `VALIDSIG` (`EXPKEYSIG` 付き) と報告して終了コード 0 で終わり、`check_upstream.py` はそれを受け入れる。VideoLAN が別の鍵で署名するようになると、確かめが失敗し、鍵と `SIGNING_KEYS` の指紋を差し替えるまで pull request は作られない。libopus の署名を確かめる公開鍵 `keys/opus.asc` の有効期限は 2027-10-18。

`upstream.yml` はスケジュールを持たない。GitHub は、60 日間動きの無い公開リポジトリのスケジュールのワークフローを止め、このリポジトリはリリースの間がそれより長くなりうるため。代わりに、analyze-loudness と analyze-spectrum の毎日の `ffmpeg-build-dispatch.yml` が `check-upstream` を送る。確認は 1 度に 1 つだけ走り、前の回の pull request が開いている間は、新しい pull request を作らない。同じ 60 日の決まりは analyze のそれぞれのアプリにも効く。片方が 60 日間動かないと、そのアプリは送らなくなり、もう片方は送り続ける。両方が止まると、毎日の確認も止まる。どちらかのアプリの `ffmpeg-build-dispatch.yml` を有効に戻すと、そのアプリの次の送信から確認が戻る。main で `upstream.yml` を手で走らせると、その 1 回の確認が走る。

自動化に要るリポジトリの設定:

- analyze の 2 つのアプリの `ffmpeg-watch.yml` の GitHub App を、このリポジトリにインストールし、リポジトリの変数 `FFMPEG_WATCH_APP_CLIENT_ID` と secret `FFMPEG_WATCH_APP_PRIVATE_KEY` を置く (`GITHUB_TOKEN` で作った pull request の `build.yml` は人の承認を待つので、必須のチェックがひとりでに始まらない)
- 「Allow auto-merge」を有効にする
- `main` に、`Build and Check on macOS 🍎` と `auto-merge` を必須にする ruleset を置く (ビルドの必須設定が無いと、`upstream.yml` は自動マージを有効にしない)

## ライセンス

このリポジトリのスクリプトは [MIT License](LICENSE)。バイナリーは、上の部品のライセンスに従う。
