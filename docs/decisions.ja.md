# 決定

> English version: [decisions.md](decisions.md)

このリポジトリについて閉じた決定: 何を選び、なぜか、何を却下し、何があれば決定を開き直すか。今どう動くかは README.md と AGENTS.md にある。

## analyze の 2 つのアプリは、ここでビルドした macOS の ffmpeg を同梱する

- **決定** (2026-12-03、操作者): analyze-loudness と analyze-spectrum は、他所のビルドではなく、このリポジトリがソースからビルドした macOS の `ffmpeg` と `ffprobe` を同梱する。
- **理由**: それまでの取得元の osxexperts.net が、2 つのアプリの定期の取得と zip のダウンロードに HTTP 429 を返した (2026-12-03 の両アプリの ffmpeg-watch がこれで失敗した)。そのため、macOS のリリースのビルドも止まった。osxexperts.net も ffmpeg.martin-riedl.de も、ビルドの正確なソースを示せない。固定した tar ファイルからのビルドなら示せる。GPL の部品を入れなければ、LGPL 2.1 以降になる。
- **決定の前に測ったこと** (2026-12-03): `macos-15` でのビルドは約 5 分 (うち FFmpeg が約 4 分)。v9.1-1 のバイナリは 23,165,256 バイト (ffmpeg) と 22,956,824 バイト (ffprobe) で、ffmpeg.martin-riedl.de の 9.1 のビルドは 66,848,272 バイトと 66,656,944 バイト。16 個のファイル (音声 10 形式と映像 6 種) で、integrated loudness・LRA・true peak が、そのビルドと同じだった。
- **却下した案**: ffmpeg.martin-riedl.de (GPL v3 のビルドで、ビルドスクリプトにタグが無く、ビルドごとのスクリプトを示せない)。osxexperts.net の 429 が止むのを待つ。Homebrew の ffmpeg (`/opt/homebrew` の下のライブラリ 18 個につながる)。

## 上流のリリースは人の手なしで下書きのリリースまで進み、公開は人が行う

- **決定** (2026-12-03、操作者): `upstream.yml` が、新しい上流のリリースを `sources.json` に書き、GitHub App のトークンで pull request を作って自動マージを有効にする。main の必須チェック (`build.yml` の macOS のビルド) が通ると GitHub がマージし、`sources.json` の push で `release.yml` が次のリリースの下書きを作る。下書きの公開は人が行う。
- **理由**: 更新は 1 つのファイルの変更で、そのビルドと確かめは CI で走る。2026 年に取り込む上流のリリースは 10 回あった (FFmpeg の最新の系列が 7 回、dav1d が 2 回、libopus が 1 回)。analyze の 2 つのアプリは、他所の ffmpeg の固定値を、すでにレビューなしでマージしている (ffmpeg-watch)。リリースの公開は人に残している。
- **確かめの拠り所**: FFmpeg は SHA256 のファイルを出さず、署名だけを出す。そのため `check_upstream.py` は、`keys/ffmpeg-devel.asc` に置いたリリースの署名の鍵 (指紋 `FCF986EA15E6E293A5644F10B4322F04D67658D8`) で確かめる。libopus は `SHA256SUMS.txt`、dav1d は `.sha256` と照らす。どちらも、tar ファイルと同じホストから HTTPS で取る。
- **App のトークンを使う理由**: `GITHUB_TOKEN` で作った pull request と push は、別のワークフローを起動しない (GitHub の文書「GITHUB_TOKEN」。例外は `workflow_dispatch` と `repository_dispatch`)。そのため、pull request で `build.yml` が走らない。
- **却下した案**: 全部の段を人が行う (定期の確認の失敗で気づき、人が pull request・マージ・タグ・公開を行う)。pull request だけを自動で作り、マージを人に残す。リリースの公開も自動にする (下書きのリリースの公開は人が行う、という規則を変えることになる)。

## 毎日の確認は analyze の 2 つのアプリから起動する

- **決定** (2026-12-03、操作者): `upstream.yml` はスケジュールを持たず、`repository_dispatch` のイベント `check-upstream` で走る。このイベントは、analyze-loudness と analyze-spectrum の毎日の `ffmpeg-build-dispatch.yml` が、App のトークンで送る。
- **理由**: GitHub は、60 日間動きの無い公開リポジトリのスケジュールのワークフローを止める (「Disabling and enabling a workflow」)。FFmpeg の最新の系列は、63 日間リリースが無かった (2026-09-18 の 9.0.2 から 2026-11-20 の 9.1 まで)。文書が止めると書いているのは、スケジュールのワークフローだけ。analyze の 2 つのアプリは、2026-06-01 以降、デフォルトブランチに commit のあった日の間隔が最長 33 日で、どちらも ffmpeg-watch が毎日走る。イベントを送るのに要るのは Contents の権限で、App はすでに持っている。
- **制限**: analyze のアプリの片方が 60 日間動かないと、その送り手は止まる。もう片方は送り続ける。2 つは毎日、違う時刻に送る。`upstream.yml` は 1 度に 1 つだけ走り、前の回の pull request が開いている間は、新しい pull request を作らない。
- **却下した案**: analyze のアプリから API で `upstream.yml` を有効に戻す (App に無い Actions の権限が要り、最大 1 日の確認が抜ける)。analyze のアプリで、状態が `disabled_inactivity` なら失敗させるだけにする (そのたびに人の手が要る)。このリポジトリに、決まった間隔で動きを作る (何が動きに数えられるかが文書に無く、bot がデフォルトブランチに commit するとリポジトリの規則に反する)。
