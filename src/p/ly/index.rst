=========
bullet.ly
=========

Self-made LilyPond scores and useful scheme functions.

Visit https://silverrainz.me/p/ly for the engraved music.

Songs
=====

.. dropdown:: 《歌（罗大佑）》

   .. lilyinclude:: ./罗大佑_歌.ly
      :loop:

.. dropdown:: 《小星星（节选）》

   .. lilyinclude:: ./吉他新思维/小星星.ly
      :loop:

Scheme Functions
================

``inc/roman-numerals.ly::romanNumeralChordEngraver``
   | Convert chord names to roman numerals
   | 将和弦名称转换为罗马数字（和弦级数）

``inc/etude.ly::make-etude``
   | Generate melodies and harmonies in 12 keys for practice
   | 为曲子生成 12 个调的旋律、和声供练习使用

``inc/small-triads.ly::{low,medium,high}PositionTriads``
   | Generate fretboard diagrams for triads on the highest 3 strings. 
   | 生成 小型三和弦__ （仅用三根高音弦组成的三和弦及转位）的吉他指板图

   __ https://silverrainz.me/p/small-triad.html
