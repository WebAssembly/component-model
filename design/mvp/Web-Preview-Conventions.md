# Web Preview 2 conventions

The "web preview 2" of the component model requires additional conventions that are too experimental to be part of the main component model spec for now. This document contains informal specifications of these conventions while they are iterated on.

All conventions documented here are expected to be properly specified or replaced by dedicated features in a final release of the component model.


## Callbacks

Callbacks are required for ergonomic bindings to many web APIs, e.g. `addEventListener` or `requestAnimationFrame`. The component model today lacks a true callback type, so here we define a convention for implementing callbacks on top of existing component model features in the interim.

In short, under this convention, callback functions are represented as resource types imported from the host. Constructing a callback actually constructs a corresponding *exported* resource type in the guest component, which has a `call` method. This allows callbacks to appear as parameters in imported functions, while allowing their implementation to be defined by the guest.

This import-calls-an-export behavior is an example of ["donut wrapping"](Explainer.md#virtualization-and-donut-wrapping) and can be represented entirely under existing component model semantics.

### The `wasm:js/callbacks` namespace

This convention defines a special `wasm:js/callbacks` namespace. A component can import resource types from `wasm:js/callbacks` using any names it chooses; each resource type is called a *callback*. For each imported callback, the guest must define its own resource type with a corresponding name, called a *callback impl*.

Callbacks and callback impls must both have constructors with a single `u64` parameter. Each callback impl must additionally have a method named `call`, which can have any signature.

To create a callback, the guest calls an imported callback constructor, e.g. `[constructor]event-listener`. This constructor on the host then calls the _exported_ constructor of the same name on the guest, constructing the callback impl. The host then wraps the callback impl's `call` method in the callback and returns it to the guest. (On the web this will create a JS function; see "JS integration" below.)

Here is a complete example of this pattern. This component imports the web APIs `addEventListener` and `requestAnimationFrame`, and requests callbacks for each by importing `event-listener` and `some-custom-frame-callback` types from `wasm:js/callbacks`. (The latter name demonstrates that there is nothing special about the callback names; they are entirely determined by the guest.) It then implements and exports both corresponding callback impl resource types, which again have the same name as the callback imports.

```wasm
(component
  ;; Import callback resource types to be used by imported functions
  (import "wasm:js/callbacks" (instance $callbacks
    (export "event-listener" (type $a (sub resource)))
    (export "[constructor]event-listener" (func
      (param "closure-ptr" u64)
      (result (own $a))
    ))

    ;; names are determined entirely by the guest
    (export "some-custom-frame-callback" (type $b (sub resource)))
    (export "[constructor]some-custom-frame-callback" (func
      (param "func-ptr" u64)
      (result (own $b))
    ))
  ))
  (alias export $callbacks "event-listener" (type $event-listener))
  (alias export $callbacks "some-custom-frame-callback" (type $frame-callback))

  ;; Import web APIs and related types
  (import "wasm:js/global" (instance $global
    (export "add-event-listener" (func (param "type" string) (param "listener" (borrow $event-listener))))
    (export "request-animation-frame" (func (param "callback" (borrow $frame-callback))))

    (export "event" (type (sub resource)))
  ))
  (alias export $global "event" (type $event))

  ;; Main program, including callback implementations
  (core module $m (; ... ;))
  (core instance $i (instantiate $m))

  ;; Export callback impl resource types and their methods
  (type $a-impl-inner (resource (rep i32) (dtor (; ... ;))))
  (type $b-impl-inner (resource (rep i32)))
  (export $a-impl "event-listener" (type $a-impl-inner))
  (export $b-impl "some-custom-frame-callback" (type $b-impl-inner))

  (func (export "[constructor]event-listener") (param "closure-ptr" u64) (result (own $a-impl))
    (canon lift (core func $i (; ... ;)))
  )
  (func (export "[method]event-listener.call") (param "self" (borrow $a-impl)) (param "event" (own $event))
    (canon lift (core func $i (; ... ;)))
  )

  (func (export "[constructor]some-custom-frame-callback") (param "p" u64) (result (own $b-impl))
    (canon lift (core func $i (; ... ;)))
  )
  (func (export "[method]some-custom-frame-callback.call") (param "self" (borrow $b-impl))
    (canon lift (core func $i (; ... ;)))
  )
)
```

Note that the actual callback signature can be literally anything—in this convention, there is no validation that the final call method's function signature is what the imported function expects. For example, there is no component-level validation that a callback passed to `add-event-listener` takes `(own $event)` as a parameter. Any such validation must be performed at runtime by the host.

Also note that the names of the constructor parameters need not match; they simply must be `u64`.

### JS integration

In JS, a *component callback* is a JS function with the following slots:
1. [[CallbackImpl]] - the guest resource object with a `call` method.
1. [[CallbackFunc]] - the JS version of the `call` method, captured at construction time.

A component callback holds a strong reference to its guest implementation via [[CallbackImpl]]. The impl's destructor will run via the impl's FinalizationRegistry when the component callback function is collected.

To `create a callback` given a guest resource object |impl|:
1. Let |callback| be a built-in function object with [[CallbackImpl]] and [[CallbackFunc]] slots whose behavior, given JS arguments |args|, performs:
    1. Return ? `Call`(|callback|.[[CallbackFunc]], |args|).
1. Set |callback|.[[CallbackImpl]] to |impl|.
1. Set |callback|.[[CallbackFunc]] to ! `Get`(|impl|, "call").
1. Return |callback|.

A *callback constructor* is a JS function with with the following slot:
1. [[CallbackImplClass]] - the constructor for the guest's corresponding impl resource type. May be empty during instantiation (e.g. while running a core start function).

To `create a callback constructor`:
1. Let |constructor| be a built-in function object with a [[CallbackImplClass]] slot.
1. Set |constructor|'s [[CallbackImplClass]] slot to **empty**.
1. Set |constructor|'s [[Call]] behaviour to throw a `TypeError`.
1. Set |constructor|'s [[Construct]] behavior, given JS arguments |args|, to perform:
    1. If |constructor|.[[CallbackImplClass]] is **empty**:
        1. Throw a RuntimeError.
    1. Let |impl| be the guest resource object ? `Construct`(|constructor|.[[CallbackImplClass]], |args|).
    1. Return `create a callback` given |impl|.

A JavaScript host cannot have a fixed set of function names to supply for `wasm:js/callbacks` imports because the names of the callbacks are arbitrarily chosen by the guest. Instead, imports from the `wasm:js/callbacks` instance work like so during the `read the instance import` step:

1. If the guest imports any resource type with name |name|:
    1. Let |constructorName| be the string-concatenation of "[constructor]" and |name|.
    1. Let |callName| be the string-concatenation of "[method]", |name|, and ".call".
    1. If the guest does not export a resource type with name |name|:
        1. Throw a TypeError.
    1. If the guest does not export a function with name |constructorName|:
        1. Throw a TypeError.
    1. If the guest does not export a function with name |callName|:
        1. Throw a TypeError.
    1. Let |constructor| be `create a callback constructor`.
    1. Let |r| be a new *host resource type* with constructor |constructor| and no destructor.
    1. Return |r| to the guest.
1. If the guest imports any constructor with name |name| and signature |hostSignature|:
    1. Let |r| be the constructor's host resource type (which exists due to validation).
    1. If |hostSignature| does not have a single `u64` parameter:
        1. Throw a TypeError.
    1. Let |guestConstructor| be the guest's exported constructor of name |name|, and let |guestSignature| be its signature.
    1. If |guestSignature| does not have a single `u64` parameter:
        1. Throw a TypeError.
    1. Return |r|'s [[ConstructorObject]].

Then later in `instantiate a component`, after `create the exports object`:

1. For each host resource type |r| that was imported from `wasm:js/callbacks`:
    1. Let |callbackConstructor| be |r|.[[ConstructorObject]].
    1. Let |exportsObject| be the guest's exports object.
    1. Let |implClass| be the *guest resource class* in |exportsObject| corresponding to |r|.
    1. Set |callbackConstructor|'s [[CallbackImplClass]] slot to |implClass|.

TODO: Full reference in JS-Reference.md
TODO: Don't get |call| from the prototype, probably get the underlying component function directly somehow
TODO: What thisValue do we have for the guest callback function? Does it matter if we go straight to the component function?


## Initialization

Some component initialization tasks cannot be performed in a core start function because the component state is not final and component exports are not yet available. This particularly matters for callbacks. Therefore, much like in the WASI `command` exec model, a specific exported component function will be run by the host as a late "start function". On web preview 2 hosts, this function is literally named "wasm:js/init", which cannot be produced by a component without using `external-id`.

When a web preview 2 host has instantiated a component, before it is returned to user code:

1. Let |exports| be the component's exports object.
1. If |exports| contains "wasm:js/init":
    1. Invoke ? `Call`(|exports|["wasm:js/init"]).


## Resource casting

The component model currently lacks a notion of resource subtyping, and by extension resource casting. Resource subtyping is expected to land as a dedicated feature but casting may take longer to develop due to a unique and complicated set of extra needs.

At a minimum, web bindings need a way to downcast resource types, e.g. for turning `Node` into `Element` or `HTMLElement` into `HTMLImageElement`. Without resource subtyping, web bindings also need upcasts. A pattern for this already exists in the `wasm:js/cast` builtin, which provides conversions to and from the special `any` resource type in `wasm:js/values`. The strategy of importing JS identity functions (like `v => v`) works just as well for resource-to-resource casts, but when resource types are involved, we can additionally make the casts fallible without requiring the component to lock down.

In Web Preview 2, the `wasm:js/cast` instance is extended to support functions that have a signature like the following:

```
(import "wasm:js/cast" (instance
  (export "anything-1" (func (param "anything" (borrow A)) (result (own B)))) ;; infallible
  (export "anything-2" (func (param "anything" (borrow A)) (result (result (own B))))) ;; fallible
))
```

That is, the `wasm:js/cast` instance will additionaly synthesize functions for any import that has a parameter of type `(borrow A)` and a result of type `(own B)` or `(result (own B))`. The function will trap on a bad cast if the result type is just `(own B)`; it will never trap if the result type if `(result (own B))`.

The resource types A and B must be defined by and imported from the host, and must not be `any`. The `wasm:js/cast` instance will not provide any functions that use other resource types.
