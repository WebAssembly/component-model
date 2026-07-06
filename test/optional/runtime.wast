;; Runtime behavior of `optional` func and instance imports.

;; An `optional` function is present iff it is given a function that is
;; present; calling it otherwise traps. A function of an `optional` instance
;; is present iff the instance is given, is present and the function is
;; present in it. An instance built by ascribing an `optional` instance type is
;; present iff every `optional` function or instance given for one of its
;; non-`optional` exports is present; if not, none of its functions is, whatever
;; was given for them. Presence is a property of the instance itself, not
;; derived from its exports, so an `optional` instance with no exports is also
;; present or not.
(component definition $Tester
  (component $Impl
    (core module $M (func (export "f") (result i32) (i32.const 42)))
    (core instance $m (instantiate $M))
    (func (export "f") (result u32) (canon lift (core func $m "f")))
    (func (export "g") optional (result u32) (canon lift (core func $m "f"))))

  ;; each `expect-*` function traps unless `f`, `i`, `i.f`, `i.g` and `empty` are
  ;; present as its name says (and calls the ones it lowers that are present);
  ;; `f-async` is never supplied and is lowered with `async`
  (component $Probe
    (import "f" (func $f optional (result u32)))
    (import "f-async" (func $f-async optional async))
    (import "i" (instance $i optional
      (export "f" (func (result u32)))
      (export "g" (func optional (result u32)))))
    (import "empty" (instance $empty optional))
    (alias export $i "f" (func $i.f))
    (alias export $i "g" (func $i.g))
    (canon optional.present (func $f) (core func $f?))
    (canon optional.present (instance $i) (core func $i?))
    (canon optional.present (func $i.f) (core func $i.f?))
    (canon optional.present (func $i.g) (core func $i.g?))
    (canon optional.present (instance $empty) (core func $empty?))
    (canon lower (func $f) (core func $f'))
    (canon lower (func $f-async) async (core func $f-async'))
    (canon lower (func $i.f) (core func $i.f'))
    (canon lower (func $i.g) (core func $i.g'))
    (core module $M
      (import "" "f?" (func $f? (result i32)))
      (import "" "i?" (func $i? (result i32)))
      (import "" "i.f?" (func $i.f? (result i32)))
      (import "" "i.g?" (func $i.g? (result i32)))
      (import "" "empty?" (func $empty? (result i32)))
      (import "" "f" (func $f (result i32)))
      (import "" "f-async" (func $f-async (result i32)))
      (import "" "i.f" (func $i.f (result i32)))
      (import "" "i.g" (func $i.g (result i32)))
      (func (export "expect-none") (result i32)
        (if (i32.ne (call $f?) (i32.const 0)) (then unreachable))
        (if (i32.ne (call $i?) (i32.const 0)) (then unreachable))
        (if (i32.ne (call $i.f?) (i32.const 0)) (then unreachable))
        (if (i32.ne (call $i.g?) (i32.const 0)) (then unreachable))
        (if (i32.ne (call $empty?) (i32.const 0)) (then unreachable))
        (i32.const 42))
      (func (export "expect-all") (result i32)
        (if (i32.ne (call $f?) (i32.const 1)) (then unreachable))
        (if (i32.ne (call $i?) (i32.const 1)) (then unreachable))
        (if (i32.ne (call $i.f?) (i32.const 1)) (then unreachable))
        (if (i32.ne (call $i.g?) (i32.const 1)) (then unreachable))
        (if (i32.ne (call $empty?) (i32.const 1)) (then unreachable))
        (if (i32.ne (call $f) (i32.const 42)) (then unreachable))
        (if (i32.ne (call $i.f) (i32.const 42)) (then unreachable))
        (if (i32.ne (call $i.g) (i32.const 42)) (then unreachable))
        (i32.const 42))
      (func (export "expect-all-but-i-g") (result i32)
        (if (i32.ne (call $f?) (i32.const 1)) (then unreachable))
        (if (i32.ne (call $i?) (i32.const 1)) (then unreachable))
        (if (i32.ne (call $i.f?) (i32.const 1)) (then unreachable))
        (if (i32.ne (call $i.g?) (i32.const 0)) (then unreachable))
        (if (i32.ne (call $empty?) (i32.const 1)) (then unreachable))
        (if (i32.ne (call $f) (i32.const 42)) (then unreachable))
        (if (i32.ne (call $i.f) (i32.const 42)) (then unreachable))
        (i32.const 42))
      (func (export "call-f") (result i32) (call $f))
      (func (export "call-f-async") (drop (call $f-async)))
      (func (export "call-i-f") (result i32) (call $i.f)))
    (core instance $m (instantiate $M (with "" (instance
      (export "f?" (func $f?))
      (export "i?" (func $i?))
      (export "i.f?" (func $i.f?))
      (export "i.g?" (func $i.g?))
      (export "empty?" (func $empty?))
      (export "f" (func $f'))
      (export "f-async" (func $f-async'))
      (export "i.f" (func $i.f'))
      (export "i.g" (func $i.g'))))))
    (func (export "expect-none") (result u32) (canon lift (core func $m "expect-none")))
    (func (export "expect-all") (result u32) (canon lift (core func $m "expect-all")))
    (func (export "expect-all-but-i-g") (result u32) (canon lift (core func $m "expect-all-but-i-g")))
    (func (export "call-f") (result u32) (canon lift (core func $m "call-f")))
    (func (export "call-f-async") (canon lift (core func $m "call-f-async")))
    (func (export "call-i-f") (result u32) (canon lift (core func $m "call-i-f")))
    ;; lets the parent probe `f` and use `$none`'s `f` as a function that is
    ;; not present
    (export "f" (func $f)))

  (instance $impl (instantiate $Impl))
  (instance $none (instantiate $Probe))
  (type $J (instance optional
    (export "f" (func (result u32)))
    (export "g" (func optional (result u32)))
    (export "h" (func (result u32)))))
  ;; present: `g` is `optional`, so omitting it doesn't matter, and the
  ;; `optional` function given for `h` (a lifted one) is present
  (instance $j-no-g (type $J)
    (export "f" (func $impl "f"))
    (export "h" (func $impl "g")))
  ;; not present: the function given for `h` is not present, which hides the
  ;; present functions given for `f` and `g`
  (instance $j-no-h (type $J)
    (export "f" (func $impl "f"))
    (export "g" (func $impl "g"))
    (export "h" (func $none "f")))
  ;; both present: there is no function given that could be not present
  (instance $empty)
  (type $Empty (instance optional))
  (instance $empty-ascribed (type $Empty))

  (instance $all (instantiate $Probe
    (with "f" (func $impl "g"))
    (with "i" (instance $impl))
    (with "empty" (instance $empty))))
  (instance $no-g (instantiate $Probe
    (with "f" (func $impl "f"))
    (with "i" (instance $j-no-g))
    (with "empty" (instance $empty-ascribed))))
  ;; `$j-no-h` is still not present when given for an import with no exports
  (instance $no-h (instantiate $Probe
    (with "i" (instance $j-no-h))
    (with "empty" (instance $j-no-h))))
  (export "expect-none" (func $none "expect-none"))
  (export "expect-all" (func $all "expect-all"))
  (export "no-g-expect-all-but-i-g" (func $no-g "expect-all-but-i-g"))
  (export "no-h-expect-none" (func $no-h "expect-none"))
  (export "none-call-f" (func $none "call-f"))
  (export "none-call-f-async" (func $none "call-f-async"))
  (export "no-h-call-i-f" (func $no-h "call-i-f"))

  (canon optional.present (func $none "f") (core func $none.f?))
  (canon optional.present (func $all "f") (core func $all.f?))
  ;; not `optional`, so always present
  (canon optional.present (func $impl "f") (core func $impl.f?))
  (canon optional.present (instance $impl) (core func $impl?))
  (core module $Main
    (import "" "none.f?" (func $none.f? (result i32)))
    (import "" "all.f?" (func $all.f? (result i32)))
    (import "" "impl.f?" (func $impl.f? (result i32)))
    (import "" "impl?" (func $impl? (result i32)))
    (func (export "run") (result i32)
      (if (i32.ne (call $none.f?) (i32.const 0)) (then unreachable))
      (if (i32.ne (call $all.f?) (i32.const 1)) (then unreachable))
      (if (i32.ne (call $impl.f?) (i32.const 1)) (then unreachable))
      (if (i32.ne (call $impl?) (i32.const 1)) (then unreachable))
      (i32.const 42)))
  (core instance $main (instantiate $Main (with "" (instance
    (export "none.f?" (func $none.f?))
    (export "all.f?" (func $all.f?))
    (export "impl.f?" (func $impl.f?))
    (export "impl?" (func $impl?))))))
  (func (export "run") (result u32) (canon lift (core func $main "run"))))

(component instance $t $Tester)
(assert_return (invoke "expect-none") (u32.const 42))
(assert_return (invoke "expect-all") (u32.const 42))
(assert_return (invoke "no-g-expect-all-but-i-g") (u32.const 42))
(assert_return (invoke "no-h-expect-none") (u32.const 42))
(assert_return (invoke "run") (u32.const 42))
(assert_trap (invoke "none-call-f") "function is not present")
(component instance $t $Tester)
(assert_trap (invoke "none-call-f-async") "function is not present")
(component instance $t $Tester)
(assert_trap (invoke "no-h-call-i-f") "function is not present")

;; A function of the nested instance exported by an `optional` instance import
;; is present iff the instance is, but the instance's type exports are fixed by
;; validation. If `i` is omitted, `i.t` is a fresh resource type that has no
;; handles. If `i` is given an `optional` instance that turns out not to be
;; present, `i.t` is still that instance's `t`, so `make` can be supplied, is
;; present and returns handles of `i.t`. A parent can get such an instance by
;; forwarding its own import (`forward`), by building one out of a function that
;; is never present (`build`) or, not tested here, by ascribing an instance type
;; and omitting an `optional` instance export whose `t` is `eq` to a live type.
(component definition $Tester2
  (component $Impl
    (type $R (resource (rep i32)))
    (export $R' "t" (type $R))
    (canon resource.new $R (core func $new))
    (core module $M
      (import "" "new" (func $new (param i32) (result i32)))
      (func (export "make") (result i32) (call $new (i32.const 7)))
      (func (export "f")))
    (core instance $m (instantiate $M (with "" (instance (export "new" (func $new))))))
    (func (export "make") (result (own $R')) (canon lift (core func $m "make")))
    (func $f (canon lift (core func $m "f")))
    (instance $n (export "f" (func $f)))
    (export "n" (instance $n)))

  ;; each `expect-*` function traps unless `i.n.f` and `make` are present as
  ;; its name says (and, if `make` is present, drops the handle it returns as
  ;; an `i.t`)
  (component $Probe
    (import "i" (instance $i optional
      (export "t" (type (sub resource)))
      (export "n" (instance (export "f" (func))))))
    (alias export $i "t" (type $t))
    (import "make" (func $make optional (result (own $t))))
    (type $own (resource (rep i32)))
    (canon optional.present (func $i "n" "f") (core func $n.f?))
    (canon optional.present (func $make) (core func $make?))
    (canon lower (func $make) (core func $make'))
    (canon resource.drop $t (core func $drop))
    (canon resource.new $own (core func $new))
    (core module $M
      (import "" "n.f?" (func $n.f? (result i32)))
      (import "" "make?" (func $make? (result i32)))
      (import "" "make" (func $make (result i32)))
      (import "" "drop" (func $drop (param i32)))
      (import "" "new" (func $new (param i32) (result i32)))
      (func (export "expect-none") (result i32)
        (if (i32.ne (call $n.f?) (i32.const 0)) (then unreachable))
        (if (i32.ne (call $make?) (i32.const 0)) (then unreachable))
        (i32.const 42))
      (func (export "expect-all") (result i32)
        (if (i32.ne (call $n.f?) (i32.const 1)) (then unreachable))
        (if (i32.ne (call $make?) (i32.const 1)) (then unreachable))
        (call $drop (call $make))
        (i32.const 42))
      (func (export "expect-only-make") (result i32)
        (if (i32.ne (call $n.f?) (i32.const 0)) (then unreachable))
        (if (i32.ne (call $make?) (i32.const 1)) (then unreachable))
        (call $drop (call $make))
        (i32.const 42))
      (func (export "drop-own-as-t") (call $drop (call $new (i32.const 0)))))
    (core instance $m (instantiate $M (with "" (instance
      (export "n.f?" (func $n.f?))
      (export "make?" (func $make?))
      (export "make" (func $make'))
      (export "drop" (func $drop))
      (export "new" (func $new))))))
    (func (export "expect-none") (result u32) (canon lift (core func $m "expect-none")))
    (func (export "expect-all") (result u32) (canon lift (core func $m "expect-all")))
    (func (export "expect-only-make") (result u32) (canon lift (core func $m "expect-only-make")))
    (func (export "drop-own-as-t") (canon lift (core func $m "drop-own-as-t"))))

  ;; supplies its own `optional` import `pi`, whose `t` is `(eq $t)`, as `i`
  (component $Forward
    (import "t" (type $t (sub resource)))
    (import "make" (func $make (result (own $t))))
    (import "pi" (instance $pi optional
      (alias outer $Forward $t (type $t'))
      (export "t" (type (eq $t')))
      (export "n" (instance (export "f" (func))))))
    (instance $probe (instantiate $Probe (with "i" (instance $pi)) (with "make" (func $make))))
    (export "expect-only-make" (func $probe "expect-only-make")))

  (instance $impl (instantiate $Impl))
  (instance $all (instantiate $Probe (with "i" (instance $impl)) (with "make" (func $impl "make"))))
  (instance $none (instantiate $Probe))
  (instance $forward (instantiate $Forward (with "t" (type $impl "t")) (with "make" (func $impl "make"))))

  ;; `$absent`'s `f` is never present, which makes `$n` and, in turn, `$built`
  ;; not present, but `$built`'s `t` is `$impl`'s `t`
  (component $Absent (import "f" (func $f optional)) (export "f" (func $f)))
  (instance $absent (instantiate $Absent))
  (type $N (instance optional (export "f" (func))))
  (instance $n (type $N) (export "f" (func $absent "f")))
  (alias export $impl "t" (type $T))
  (type $I (instance optional
    (alias outer $Tester2 $T (type $T'))
    (export "t" (type (eq $T')))
    (export "n" (instance (export "f" (func))))))
  (instance $built (type $I) (export "t" (type $T)) (export "n" (instance $n)))
  (instance $build (instantiate $Probe (with "i" (instance $built)) (with "make" (func $impl "make"))))

  (export "expect-all" (func $all "expect-all"))
  (export "expect-none" (func $none "expect-none"))
  (export "forward-expect-only-make" (func $forward "expect-only-make"))
  (export "build-expect-only-make" (func $build "expect-only-make"))
  (export "none-drop-own-as-t" (func $none "drop-own-as-t")))

(component instance $t2 $Tester2)
(assert_return (invoke "expect-all") (u32.const 42))
(assert_return (invoke "expect-none") (u32.const 42))
(assert_return (invoke "forward-expect-only-make") (u32.const 42))
(assert_return (invoke "build-expect-only-make") (u32.const 42))
(assert_trap (invoke "none-drop-own-as-t") "handle index 1 used with the wrong type")

;; An omitted type import is supplied by the `instantiate`, according to the
;; type of the component it names, as if by a `with` argument. `$User`'s import
;; `c` declares `u` as `(eq $t)`, so omitting `u` supplies `$R` and dropping a
;; `u` in `c` runs `$R`'s destructor. That the component given for `c` declares
;; `u` as `(sub resource)` doesn't make the omitted `u` a fresh resource type.
(component definition $Tester3
  (component $A
    (import "u" (type $u (sub resource)))
    (canon resource.drop $u (core func $drop))
    (func (export "drop") (param "x" (own $u)) (canon lift (core func $drop))))

  ;; `run` traps unless `c`'s `drop` runs `$R`'s destructor
  (component $User
    (import "c" (component $C
      (import "t" (type $t (sub resource)))
      (import "u" (type $u (eq $t)))
      (export "drop" (func (param "x" (own $u))))))
    (core module $Dtor
      (global $dropped (export "dropped") (mut i32) (i32.const 0))
      (func (export "dtor") (param i32) (global.set $dropped (i32.const 1))))
    (core instance $dtor (instantiate $Dtor))
    (type $R (resource (rep i32) (dtor (core func $dtor "dtor"))))
    (instance $c (instantiate $C (with "t" (type $R))))
    (canon resource.new $R (core func $new))
    (canon lower (func $c "drop") (core func $drop'))
    (core module $M
      (import "" "new" (func $new (param i32) (result i32)))
      (import "" "drop" (func $drop (param i32)))
      (import "" "dropped" (global $dropped (mut i32)))
      (func (export "run") (result i32)
        (call $drop (call $new (i32.const 7)))
        (if (i32.ne (global.get $dropped) (i32.const 1)) (then unreachable))
        (i32.const 42)))
    (core instance $m (instantiate $M (with "" (instance
      (export "new" (func $new))
      (export "drop" (func $drop'))
      (export "dropped" (global $dtor "dropped"))))))
    (func (export "run") (result u32) (canon lift (core func $m "run"))))

  (instance $user (instantiate $User (with "c" (component $A))))
  (export "run" (func $user "run")))

(component instance $t3 $Tester3)
(assert_return (invoke "run") (u32.const 42))

;; `optional.present` can be called at any time, including from `realloc` and
;; `post-return`, during which calling a lowered import traps
(component definition $Tester4
  (component $C
    (import "f" (func $f optional))
    (canon optional.present (func $f) (core func $f?))
    (core module $M
      (import "" "f?" (func $f? (result i32)))
      (memory (export "mem") 1)
      (global $realloc-called (mut i32) (i32.const 0))
      (global $post-return-called (mut i32) (i32.const 0))
      (func (export "realloc") (param i32 i32 i32 i32) (result i32)
        (if (i32.ne (call $f?) (i32.const 1)) (then unreachable))
        (global.set $realloc-called (i32.const 1))
        (i32.const 16))
      (func (export "run") (param i32 i32) (result i32) (i32.const 42))
      (func (export "post-return") (param i32)
        (if (i32.ne (call $f?) (i32.const 1)) (then unreachable))
        (global.set $post-return-called (i32.const 1)))
      (func (export "expect-called") (result i32)
        (if (i32.ne (global.get $realloc-called) (i32.const 1)) (then unreachable))
        (if (i32.ne (global.get $post-return-called) (i32.const 1)) (then unreachable))
        (i32.const 42)))
    (core instance $m (instantiate $M (with "" (instance (export "f?" (func $f?))))))
    (func (export "run") (param "s" string) (result u32)
      (canon lift (core func $m "run")
        (memory (core memory $m "mem")) (realloc (core func $m "realloc"))
        (post-return (core func $m "post-return"))))
    (func (export "expect-called") (result u32) (canon lift (core func $m "expect-called"))))

  (core module $M (func (export "f")))
  (core instance $m (instantiate $M))
  (func $f (canon lift (core func $m "f")))
  (instance $c (instantiate $C (with "f" (func $f))))
  (export "run" (func $c "run"))
  (export "expect-called" (func $c "expect-called")))

(component instance $t4 $Tester4)
(assert_return (invoke "run" (str.const "hi")) (u32.const 42))
(assert_return (invoke "expect-called") (u32.const 42))
