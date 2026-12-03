# 工具使用与可自动化范围

所有路径从 skill 目录解析。以下 `SKILL_DIR` 指包含 `SKILL.md` 的目录，`PY` 选用已有、已安装所需依赖的 Python 环境。不要为了运行工具安装全局软件。

```sh
SKILL_DIR=/absolute/path/to/image-score-to-jianpu
PY=/absolute/path/to/existing/.venv/bin/python
CACHE="$HOME/.cache/agents/image-score-task"
mkdir -p "$CACHE"
```

## MIDI 事件报告与比较

依赖 mido。轨号零起算；默认全部轨，不猜旋律在哪一轨。先从报告的 notes/programs 确认目标轨。

```sh
"$PY" "$SKILL_DIR/scripts/midi_audit.py" report output.midi > "$CACHE/midi-report.json"
"$PY" "$SKILL_DIR/scripts/midi_audit.py" report output.midi --track 2
"$PY" "$SKILL_DIR/scripts/midi_audit.py" compare piano.midi flute.midi --track 2
"$PY" "$SKILL_DIR/scripts/midi_audit.py" compare piano.midi flute.midi --track 2 --notes-only
```

`report` 包含原始键位事件、成对音符的起止 ticks、精确四分拍分数、秒数、力度、program、CC 和全局 tempo。默认 120 BPM 的 MIDI 也有明确的有效 tempo 图；其他轨上的 tempo 变化同样影响选中的旋律轨。

`compare`：相同返回 0，存在差异返回 1，解析失败或不支持的结构返回 2。不要把“发现差异”的退出 1 当成脚本崩溃。默认区分 notes、tempo、program、CC、velocity 和事件顺序；`--notes-only` 忽略力度、program/CC，但仍比较音高、按键起止的拍数/秒数和速度，不会把加速播放判成相同。

### 明确的工具边界

- 不是通用 MIDI 合成器。支持 PPQN 的 type 0/1，以及每个 channel 只属于一个轨、Note On/Off 可在轨内严格配对的常规输出。
- 合法但共享 channel/跨轨配对的 MIDI 不在工具范围内，会明确报错；这不表示原 MIDI 非法。不同 channel 的独立多轨和跨轨 tempo 可用。
- 未建模的弯音、触后、SysEx 等表现事件直接拒绝，不默默丢弃再声称演奏相同。
- Note Number 不等于乐器最终声学频率；踏板、包络、同一通道的合成器状态也不能仅用按键时长推断。比较相同并不保证音频波形相同。
- `report` 不推断原谱的延音线/圆滑线，不判断某处休止是否正确；这些须和人工独立确认的原图记录比对。
- 音符分数和事件序列可以机械核对，但“独立预期”不能从待测转录代码再抄一遍，否则只是自证。

例如，原图独立确认 F 调中一个 `1` 应从某小节的第 `3/4` 拍位置起、持续 `5/4` 拍：在报告中找对应 pitch（还要确认八度），核对唯一 Note On 和合并时长。不要只检查总曲长，也不能只看某一小节的截图有弧。

报告可能很长，分析时使用上下文工具或短 Python 程序只打印目标小节与统计，不把整份 MIDI JSON 塞进模型上下文。

## 等字号原新对照图

依赖 Pillow。先分别量出原图和新图中**数字/符头本体**的像素高度，排除低音点、时值线和附点；尽量取同类字符的多个样本。两个参数是人测值，脚本不会自动识谱。

```sh
"$PY" "$SKILL_DIR/scripts/compare_images.py" original.png rendered.png "$CACHE/compare.png" \
  --left-note-height 12 --right-note-height 24 --target-note-height 40
```

脚本分别以 `40/12`、`40/24` 缩放，保持纵横比，输出白底 PNG，并报告缩放系数及尺寸。不是整页等宽或等高；分辨率低的原图放大后仍可能模糊。整图比较默认顶端对齐，左右内容高度可以不同。

若需逐行对照，先让临时渲染的每行包含与原图相同的小节；不改正式交付源谱。可使用 `--rows` 指定人工确认的行带和旋律基线。示意 `rows.json`：

```json
[
  {
    "label": "Bars 1-5",
    "left": [0, 0, 1000, 350],
    "right": [0, 0, 1500, 450],
    "left_anchor": 250,
    "right_anchor": 350
  },
  {
    "label": "Bars 6-10",
    "left": [0, 350, 1000, 350],
    "right": [0, 450, 1500, 450],
    "left_anchor": 250,
    "right_anchor": 350
  }
]
```

以上坐标是假定两张输入分别至少 1000×700、1500×900 的示例，不可照搬。矩形为 `[x, y, width, height]`；anchor 为**裁切带内部**的 y 偏移，应选择旋律数字的同类基线。不指定 anchor 时逐行比较对齐各裁切带的底部。先看首尾样张，确认没有切掉弧线、歌词、下一行的和弦名，再交付整图。

```sh
"$PY" "$SKILL_DIR/scripts/compare_images.py" original.png rendered.png "$CACHE/rows.png" \
  --left-note-height 12 --right-note-height 24 --rows "$CACHE/rows.json"
```

输入 JPEG 按 EXIF 方向展开后再使用坐标；透明图合成白底。越界矩形、非正字号和覆盖输入图的输出路径会报错，不静默补边或覆盖原图。中文标题使用 `--font /path/to/cjk-font.ttf --left-label 原谱 --right-label 新谱`；默认英文标题不依赖系统中文字体。

## 编译/音频的执行约束

- 先确认本机可用的 jianpu-ly/LilyPond，以及项目实际使用哪个 Python。不要自动同步整个项目依赖。
- 不要直接依赖 `jianpu-ly file.jianpu` 的终端交互行为；某些版本会自行写文件或打开查看器。可用 `process_input()` 写到指定临时 `.ly`，然后显式运行 LilyPond。
- 外部命令保留 stderr，失败返回非零。任务可能较长时后台启动，完成后检查产物；不要通过循环 sleep/poll 等待。
- Sphinx 缓存和自动构建状态与独立编译不同；在同一 outdir 上同时构建会污染验收。用独立 outdir/doctree 测试，用户允许更新正式预览时再验证正式 HTML 的引用。
- 原谱没有音色、速度或编配信息时，测试所选值必须和原图事实分开，不默默当成转录的一部分。

## 维护测试

```sh
PYTHONDONTWRITEBYTECODE=1 "$PY" -m unittest discover -s "$SKILL_DIR/tests" -v
```

测试仅覆盖脚本行为，不证明图片识谱正确。需要 mido、Pillow；测试临时文件在 `~/.cache/agents/` 的专用子目录，测试目录自动清理。
