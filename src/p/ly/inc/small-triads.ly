% ==============
% small-triad.ly
% ==============
%
% Generate fretboard diagrams for triads on the highest 3 strings.
%
% .. seealso::
%
%    https://music.stackexchange.com/questions/123075/how-do-i-customize-the-fingerings-in-fretboard-diagrams-when-using-predefined-gu/123077#123077

\version "2.24.0"

\include "predefined-guitar-fretboards.ly"

#(define define-small-triad-diagram (define-scheme-function
    (base 4st 5st 6st) (integer? integer? integer? integer?)
    (string-join
       (list "x" "x" "x"  ; the highest 3 strings are always muted
         (number->string (+ base 4st))
         (number->string (+ base 5st))
         (number->string (+ base 6st))
         "") ; make sure the last elements also have a trailing semicolon (;)
       ";")))

#(define (define-a-style-triad-diagram base)
   (define-small-triad-diagram base
      0 ; root
      0 ; 3rd
     -2 ; 5th
   ))

#(define (define-am-style-triad-diagram base)
   (define-small-triad-diagram base
      0 ; root
     -1 ; 3rd
     -2 ; 5th
   ))

#(define (define-d-style-triad-diagram base)
   (define-small-triad-diagram base
     -1 ; 5th
      0 ; root
     -1 ; 3rd
   ))

#(define (define-dm-style-triad-diagram base)
   (define-small-triad-diagram base
     -1 ; 5th
      0 ; root
     -2 ; 3rd
   ))

#(define (define-e-style-triad-diagram base)
   (define-small-triad-diagram base
      1 ; 3rd
      0 ; 5th
      0 ; root
   ))

#(define (define-em-style-triad-diagram base)
   (define-small-triad-diagram base
      0 ; 3rd
      0 ; 5th
      0 ; root
   ))

#(define store-triad-diagrams (define-scheme-function
  (chord diagram) (ly:music? string?)
  #{
    \storePredefinedDiagram  % <--- What we want to do.
      #default-fret-table    % <--- Where to store the following diagram.
      $chord                 % <--- Which chord we want to (re-)define.
      #guitar-tuning         % <--- Which string tuning will be used.
      $diagram
  #}))


lowPositionTriads = #(define-void-function
   () ()
   #{
    \store-triad-diagrams \chordmode { c     } #(define-a-style-triad-diagram  5)
    \store-triad-diagrams \chordmode { d:m   } #(define-am-style-triad-diagram 7)
    \store-triad-diagrams \chordmode { e:m/b } #(define-dm-style-triad-diagram 5)
    \store-triad-diagrams \chordmode { f/c   } #(define-d-style-triad-diagram  6)
    \store-triad-diagrams \chordmode { g/b   } #(define-e-style-triad-diagram  3)
    \store-triad-diagrams \chordmode { a:m/c } #(define-em-style-triad-diagram 5)
  #})

mediumPositionTriads = #(define-void-function
   () ()
   #{
    \store-triad-diagrams \chordmode { c/e   } #(define-e-style-triad-diagram  8)
    \store-triad-diagrams \chordmode { d:m/f } #(define-em-style-triad-diagram 10)
    \store-triad-diagrams \chordmode { e:m   } #(define-am-style-triad-diagram 9)
    \store-triad-diagrams \chordmode { f     } #(define-a-style-triad-diagram  10)
    \store-triad-diagrams \chordmode { g/d   } #(define-d-style-triad-diagram  8)
    \store-triad-diagrams \chordmode { a:m/e } #(define-dm-style-triad-diagram 10)
  #})

highPositionTriads = #(define-void-function
   () ()
   #{
    \store-triad-diagrams \chordmode { c/g   } #(define-d-style-triad-diagram  13)
    \store-triad-diagrams \chordmode { d:m/a } #(define-dm-style-triad-diagram 15)
    \store-triad-diagrams \chordmode { e:m/g } #(define-em-style-triad-diagram 12)
    \store-triad-diagrams \chordmode { f/a   } #(define-e-style-triad-diagram  13)
    \store-triad-diagrams \chordmode { g     } #(define-a-style-triad-diagram  12)
    \store-triad-diagrams \chordmode { a:m   } #(define-am-style-triad-diagram 14)
  #})
