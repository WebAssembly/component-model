;; Validation of `outer` aliases that cross the boundary of a `component` type:
;; like a `component` definition, a `component` type may not alias a type that
;; transitively refers to a resource type, whereas `instance` type boundaries
;; are transparent.

;; a `component` type may alias the resource-free types of its enclosing
;; component...

(component definition $C
  (core type $CT (func (param i32) (result i32)))
  (type $T (tuple u32 string))
  (type $F (func (param "t" $T) (result $T)))
  (type $I (instance (export "f" (func (type $F)))))
  (type $U (component (import "i" (instance (type $I)))))
  (type (component
    (alias outer $C $CT (core type $ct))
    (alias outer $C $T (type $t))
    (alias outer $C $F (type $f))
    (alias outer $C $I (type $i))
    (alias outer $C $U (type $u))
    (import "f" (func (type $f)))
    (import "i" (instance (type $i)))
    (import "c" (component (type $u)))
    (export "g" (func (param "t" $t)))
  ))
)

;; ...including instance and component types that use resource types, as long
;; as each resource type is imported or exported by the aliased type itself

(component definition $C
  (type $I (instance
    (export "r" (type $r (sub resource)))
    (export "f" (func (param "self" (borrow $r))))
  ))
  (type $U (component
    (import "r" (type $r (sub resource)))
    (export "s" (type $s (sub resource)))
    (export "f" (func (param "r" (own $r)) (result (own $s))))
  ))
  (type (component
    (alias outer $C $I (type $i))
    (alias outer $C $U (type $u))
    (import "i" (instance (type $i)))
    (export "c" (component (type $u)))
  ))
)

;; a `component` type may also alias the resource types that it imports or
;; exports itself, either directly (ct=0) or from nested `instance` types
;; (crossing only `instance` type boundaries)

(component definition
  (type $CT (component
    (import "r" (type $R (sub resource)))
    (alias outer $CT $R (type $r0))
    (import "f" (func (param "r" (borrow $r0))))
    (type $IT (instance
      (alias outer $CT $R (type $r1))
      (export "f" (func (param "r" (borrow $r1))))
      (type (instance
        (alias outer $CT $R (type $r2))
        (export "g" (func (result (own $r2))))
      ))
    ))
    (import "i" (instance (type $IT)))
    (export "j" (instance (type $IT)))
    (export "s" (type $S (sub resource)))
    (export "k" (instance
      (export "h" (func (param "r" (borrow $R)) (result (own $S))))
    ))
  ))
)

;; (just as `instance` types nested in a component may alias the component's
;; resource types)

(component definition $C
  (type $R (resource (rep i32)))
  (type (instance
    (alias outer $C $R (type $r))
    (type (instance
      (alias outer $C $R (type $r))
      (export "f" (func (param "r" (borrow $r))))
    ))
  ))
)

;; however, a `component` type may not alias a resource type of its enclosing
;; component, whether defined, imported or exported...

(assert_invalid
  (component $C
    (type $R (resource (rep i32)))
    (type (component (alias outer $C $R (type $r))))
  )
  "transitively refers to resources")

(assert_invalid
  (component $C
    (import "r" (type $R (sub resource)))
    (type (component (alias outer $C $R (type $r))))
  )
  "transitively refers to resources")

(assert_invalid
  (component $C
    (type $R (resource (rep i32)))
    (export $R' "r" (type $R))
    (type (component (alias outer $C $R' (type $r))))
  )
  "transitively refers to resources")

(assert_invalid
  (component
    (type (resource (rep i32)))
    (type (component (alias outer 1 0 (type))))
  )
  "transitively refers to resources")

;; ...nor any type that transitively refers to one

(assert_invalid
  (component $C
    (type $R (resource (rep i32)))
    (type $B (borrow $R))
    (type (component (alias outer $C $B (type $b))))
  )
  "transitively refers to resources")

(assert_invalid
  (component $C
    (type $R (resource (rep i32)))
    (type $L (list (own $R)))
    (type (component (alias outer $C $L (type $l))))
  )
  "transitively refers to resources")

(assert_invalid
  (component $C
    (type $R (resource (rep i32)))
    (type $F (func (param "r" (borrow $R))))
    (type (component (alias outer $C $F (type $f))))
  )
  "transitively refers to resources")

(assert_invalid
  (component $C
    (type $R (resource (rep i32)))
    (type $I (instance (export "r" (type (eq $R)))))
    (type (component (alias outer $C $I (type $i))))
  )
  "transitively refers to resources")

;; the implicit `outer` aliases injected by text-format name resolution are
;; subject to the same rule

(assert_invalid
  (component
    (type $R (resource (rep i32)))
    (type (component (import "r" (type (eq $R)))))
  )
  "transitively refers to resources")

(assert_invalid
  (component
    (type $R (resource (rep i32)))
    (type (component (export "r" (type (eq $R)))))
  )
  "transitively refers to resources")

(assert_invalid
  (component
    (import "r" (type $R (sub resource)))
    (type $I (instance (export "r" (type (eq $R)))))
    (type (component (import "i" (instance (type $I)))))
  )
  "transitively refers to resources")

;; the rule applies wherever a `component` type is written, including inline
;; as the type of an import, so that an `outer` alias of an imported component
;; can always be replaced by a copy of the import

(assert_invalid
  (component $C
    (import "r" (type $R (sub resource)))
    (import "c" (component
      (alias outer $C $R (type $r))
      (export "r" (type (eq $r)))
    ))
  )
  "transitively refers to resources")

;; an alias is rejected if any of the boundaries it crosses is a `component`
;; type boundary: an `instance` type in a `component` type...

(assert_invalid
  (component $C
    (type $R (resource (rep i32)))
    (type (component
      (type (instance (alias outer $C $R (type $r))))
    ))
  )
  "transitively refers to resources")

(assert_invalid
  (component
    (import "r" (type $R (sub resource)))
    (type (component
      (import "i" (instance (export "r" (type (eq $R)))))
    ))
  )
  "transitively refers to resources")

;; ...a `component` type in an `instance` type...

(assert_invalid
  (component $C
    (type $R (resource (rep i32)))
    (type (instance
      (type (component (alias outer $C $R (type $r))))
    ))
  )
  "transitively refers to resources")

(assert_invalid
  (component
    (import "r" (type $R (sub resource)))
    (import "i" (instance
      (export "c" (component (export "r" (type (eq $R)))))
    ))
  )
  "transitively refers to resources")

;; ...and a `component` type in a `component` type

(assert_invalid
  (component $C
    (type $R (resource (rep i32)))
    (type (component
      (type (component (alias outer $C $R (type $r))))
    ))
  )
  "transitively refers to resources")
