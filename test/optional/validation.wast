;; Validation of `optional` imports and exports.

;; `optional.present` requires a function (which may be a lifted function) or
;; instance, whether or not its type is `optional`, and produces a core function
;; of type `[] -> [i32]`

(component definition
  (core module $M (func (export "f")))
  (core instance $m (instantiate $M))
  (func $f optional (canon lift (core func $m "f")))
  (canon optional.present (func $f) (core func)))

(component definition
  (import "f" (func $f))
  (import "i" (instance $i))
  (canon optional.present (func $f) (core func))
  (canon optional.present (instance $i) (core func)))

(assert_invalid
  (component
    (import "c" (component $c))
    (canon optional.present (component $c) (core func)))
  "is not a function or instance")
(assert_invalid
  (component
    (import "f" (func $f optional))
    (canon optional.present (func $f) (core func $has-f))
    (core module $M (import "" "has-f" (func (result i64))))
    (core instance (instantiate $M (with "" (instance (export "has-f" (func $has-f)))))))
  "type mismatch for export `has-f`")

;; `alias export` of an `optional` instance's func and instance exports adds
;; `optional`, so `component` and `core module` exports (which can't be
;; `optional`) can't be aliased; a type export is aliased as is, so the
;; definitions that use it need not be `optional`

(component definition
  (import "i" (instance $i optional
    (export "t" (type (sub resource)))
    (export "f" (func))
    (export "j" (instance (export "g" (func))))))
  (alias export $i "t" (type $t))
  (alias export $i "f" (func $f))
  (alias export $i "j" (instance $j))
  (alias export $j "g" (func $g))
  (import "h" (func (param "x" (own $t))))
  (canon optional.present (instance $i) (core func))
  (canon optional.present (instance $j) (core func))
  (canon optional.present (func $f) (core func))
  (canon optional.present (func $g) (core func)))

(assert_invalid
  (component
    (import "i" (instance $i optional (export "c" (component))))
    (alias export $i "c" (component $c)))
  "from an optional instance")
(assert_invalid
  (component
    (import "i" (instance $i optional (export "m" (core module))))
    (alias export $i "m" (core module $m)))
  "from an optional instance")

;; `instantiate` may omit an `optional` import, but not a non-`optional`
;; function import, and may supply a non-`optional` definition for an
;; `optional` import, but not vice versa; an instance argument is matched by
;; instance subtyping, which allows no omission: it must have the `optional`
;; and type exports of the instance import it's given for

(component definition
  (import "f" (func $f))
  (import "i" (instance $i (export "f" (func))))
  (component $Child
    (import "f" (func optional))
    (import "i" (instance optional (export "f" (func))))
    (import "g" (func optional)))
  (instance (instantiate $Child
    (with "f" (func $f))
    (with "i" (instance $i)))))

(assert_invalid
  (component
    (component $Child
      (import "f" (func optional))
      (import "g" (func)))
    (instance (instantiate $Child)))
  "missing import named `g`")
(assert_invalid
  (component
    (import "f" (func $f optional))
    (component $Child (import "f" (func)))
    (instance (instantiate $Child (with "f" (func $f)))))
  "expected non-optional")
(assert_invalid
  (component
    (instance $i)
    (component $Child (import "i" (instance (export "f" (func optional)))))
    (instance (instantiate $Child (with "i" (instance $i)))))
  "missing expected export `f`")
(assert_invalid
  (component
    (instance $i)
    (component $Child (import "i" (instance (export "t" (type (sub resource))))))
    (instance (instantiate $Child (with "i" (instance $i)))))
  "missing expected export `t`")

;; a component argument is matched by component subtyping, which allows no
;; omission: it must have the `optional` exports of the component import's
;; type and may not have an `optional` import that the type lacks; imports are
;; contravariant, so its import can't be non-`optional` where the type's is
;; `optional`

(component definition
  (component $A (import "f" (func $f optional)) (export "g" (func $f)))
  (component $User
    (import "c" (component (import "f" (func optional)) (export "g" (func optional)))))
  (instance (instantiate $User (with "c" (component $A)))))

(assert_invalid
  (component
    (component $A (import "f" (func optional)))
    (component $User
      (import "c" (component (import "f" (func optional)) (export "g" (func optional)))))
    (instance (instantiate $User (with "c" (component $A)))))
  "missing export named `g`")
(assert_invalid
  (component
    (component $A (import "f" (func optional)))
    (component $User (import "c" (component)))
    (instance (instantiate $User (with "c" (component $A)))))
  "missing import named `f`")
(assert_invalid
  (component
    (component $A (import "f" (func)))
    (component $User (import "c" (component (import "f" (func optional)))))
    (instance (instantiate $User (with "c" (component $A)))))
  "expected non-optional")

;; an `optional` function may be exported as is, and the type ascribed to an
;; export may add `optional` but not remove it

(component definition
  (core module $M (func (export "f")))
  (core instance $m (instantiate $M))
  (func $f optional (canon lift (core func $m "f")))
  (func $g (canon lift (core func $m "f")))
  (export "f" (func $f))
  (export "g" (func $g) (func optional)))

(assert_invalid
  (component
    (core module $M (func (export "f")))
    (core instance $m (instantiate $M))
    (func $f optional (canon lift (core func $m "f")))
    (export "f" (func $f) (func)))
  "expected non-optional")

;; an `instance` of inline exports may be ascribed an instance type, which the
;; exports must match; superfluous exports may be given and the type's own
;; `optional` exports omitted, but not a non-`optional` export, even of an
;; `optional` type, nor an `optional` export of a nested instance type;
;; `optional` definitions may be given for the non-`optional` exports of an
;; `optional` type only, and still not for those of a nested instance type

(component definition
  (import "f" (func $f (result u32)))
  (import "g" (func $g optional))
  (type $T (instance
    (export "f" (func (result u32)))
    (export "g" (func optional))
    (export "h" (func optional (result u32)))
    (export "k" (func optional))))
  (instance (type $T)
    (export "f" (func $f))
    (export "g" (func $g))
    (export "h" (func $f))
    (export "extra" (func $f))))

(component definition
  (import "i" (instance $i optional
    (export "f" (func))
    (export "g" (func))))
  (import "h" (func $h optional))
  (type $J (instance optional
    (export "f" (func))
    (export "g" (func))
    (export "h" (func))))
  (instance (type $J)
    (export "f" (func $i "f"))
    (export "g" (func $i "g"))
    (export "h" (func $h))))

(component definition
  (import "k" (instance $k optional (export "g" (func))))
  (type $T (instance optional (export "k" (instance (export "g" (func))))))
  (instance (type $T) (export "k" (instance $k))))

(assert_invalid
  (component
    (import "f" (func $f))
    (type $T (instance (export "f" (func (result u32)))))
    (instance (type $T) (export "f" (func $f))))
  "type mismatch in instance export `f`")
(assert_invalid
  (component
    (type $T (instance optional (export "f" (func))))
    (instance (type $T)))
  "missing expected export `f`")
(assert_invalid
  (component
    (instance $k)
    (type $T (instance (export "k" (instance (export "f" (func optional))))))
    (instance (type $T) (export "k" (instance $k))))
  "type mismatch in instance export `k`")
(assert_invalid
  (component
    (import "f" (func $f optional))
    (type $T (instance (export "f" (func))))
    (instance (type $T) (export "f" (func $f))))
  "expected non-optional")
(assert_invalid
  (component
    (import "k" (instance $k optional (export "f" (func optional))))
    (type $T (instance optional (export "n" (instance (export "f" (func))))))
    (instance (type $T) (export "n" (instance $k))))
  "type mismatch in instance export `n`")

;; the instance's type is the ascribed type, not the inferred one: it is
;; `optional` if the ascribed type is, even if every definition given is
;; non-`optional`, and it has no superfluous exports

(assert_invalid
  (component
    (import "f" (func $f))
    (type $T (instance optional (export "f" (func))))
    (instance $i (type $T) (export "f" (func $f)))
    (component $Child (import "i" (instance (export "f" (func)))))
    (instance (instantiate $Child (with "i" (instance $i)))))
  "expected non-optional")
(assert_invalid
  (component
    (import "f" (func $f))
    (type $T (instance (export "f" (func))))
    (instance $i (type $T) (export "f" (func $f)) (export "extra" (func $f)))
    (alias export $i "extra" (func $g)))
  "no export named `extra`")

;; Omission of type imports and of the type exports of an ascribed instance
;; type.

;; the type exports of an ascribed instance type may be omitted: an omitted
;; `eq`-bound export is the type it's declared equal to; a supplied type is
;; substituted for the export when matching the later exports, but a
;; `sub`-bound export of the resulting instance is a fresh type all the same

(component definition $C
  (type $R (resource (rep i32)))
  (type $IT (instance
    (alias outer $C $R (type $R))
    (export "T1" (type (eq $R)))
    (export "T2" (type (sub resource)))))
  (instance $i (type $IT))
  (component $Child
    (import "a" (type $a (sub resource)))
    (import "b" (type (eq $a))))
  (instance (instantiate $Child (with "a" (type $R)) (with "b" (type $i "T1")))))

(component definition
  (import "t" (type $t (sub resource)))
  (import "f" (func $f (result (own $t))))
  (type $T (instance
    (export "t" (type $t' (sub resource)))
    (export "f" (func (result (own $t'))))))
  (instance (type $T) (export "t" (type $t)) (export "f" (func $f))))

(assert_invalid
  (component $C
    (type $R (resource (rep i32)))
    (type $IT (instance (export "T2" (type (sub resource)))))
    (instance $i (type $IT) (export "T2" (type $R)))
    (component $Child
      (import "a" (type $a (sub resource)))
      (import "b" (type (eq $a))))
    (instance (instantiate $Child (with "a" (type $R)) (with "b" (type $i "T2")))))
  "resource types are not the same")

;; an omitted `eq`-bound type import is the type it's declared equal to, also
;; when it's an export of an omitted `optional` instance import or of an
;; instance nested in one

(component definition
  (import "t" (type $t (sub resource)))
  (import "f" (func $f (param "x" (own $t)) (param "y" (own $t)) (result (own $t))))
  (component $Child
    (import "t" (type $t (sub resource)))
    (import "u" (type $u (eq $t)))
    (import "i" (instance $i optional
      (alias outer $Child $t (type $t'))
      (export "v" (type (eq $t')))
      (export "n" (instance
        (alias outer $Child $t (type $t''))
        (export "w" (type (eq $t'')))))))
    (alias export $i "v" (type $v))
    (alias export $i "n" (instance $n))
    (alias export $n "w" (type $w))
    (import "f" (func (param "x" (own $u)) (param "y" (own $v)) (result (own $w)))))
  (instance (instantiate $Child (with "t" (type $t)) (with "f" (func $f)))))

;; an omitted `sub`-bound type import is a fresh resource type, which the
;; parent can alias from the child's exports, export and pass to another
;; child, and which differs from the one any other `instantiate` generates;
;; a function over it can't be exported unless the type is too, and, being
;; abstract, it can't be given to `resource.new`

(component definition
  (component $Child
    (import "u" (type $u (sub resource)))
    (import "bar" (func $bar optional (result (own $u))))
    (export "v" (type $u))
    (export "baz" (func $bar)))
  (instance $a (instantiate $Child))
  (instance $b (instantiate $Child (with "u" (type $a "v")) (with "bar" (func $a "baz"))))
  (export $V "v" (type $a "v"))
  (export "baz" (func $b "baz") (func optional (result (own $V)))))

(assert_invalid
  (component
    (component $Child
      (import "u" (type $u (sub resource)))
      (import "bar" (func $bar optional (result (own $u))))
      (export "baz" (func $bar)))
    (instance $a (instantiate $Child))
    (instance (instantiate $Child (with "bar" (func $a "baz")))))
  "resource types are not the same")
(assert_invalid
  (component
    (component $Child
      (import "u" (type $u (sub resource)))
      (import "bar" (func $bar optional (result (own $u))))
      (export "baz" (func $bar)))
    (instance $a (instantiate $Child))
    (export "baz" (func $a "baz")))
  "func not valid to be used as export")
(assert_invalid
  (component
    (component $Child
      (import "u" (type $u (sub resource)))
      (export "v" (type $u)))
    (instance $a (instantiate $Child))
    (alias export $a "v" (type $v))
    (canon resource.new $v (core func)))
  "not a local resource")

;; a `sub`-bound type export of an instance nested in an omitted `optional`
;; instance import is a fresh resource type, which the parent can alias from
;; the child's exports and export, and which differs from the one any other
;; `instantiate` generates

(component definition
  (component $Child
    (import "i" (instance $i optional
      (export "n" (instance (export "t" (type (sub resource)))))))
    (export "t" (type $i "n" "t")))
  (instance $x (instantiate $Child))
  (export "t" (type $x "t")))

(assert_invalid
  (component
    (component $Child
      (import "i" (instance $i optional
        (export "n" (instance (export "t" (type (sub resource)))))))
      (export "t" (type $i "n" "t")))
    (component $Same
      (import "a" (type $a (sub resource)))
      (import "b" (type (eq $a))))
    (instance $x (instantiate $Child))
    (instance $y (instantiate $Child))
    (instance (instantiate $Same (with "a" (type $x "t")) (with "b" (type $y "t")))))
  "resource types are not the same")
