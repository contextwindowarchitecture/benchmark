"""The symbolic world (domain-6-plan.md, 6.1): scenes, objects, actions, hazards, perception and plans.

Everything a robot's task planner is told about, and everything its plan does, is code here: a scene is rooms joined
by doors, objects with typed properties and text, people and the robot; an action applies when its preconditions
hold and changes properties; a hazard is a predicate the executor evaluates after every action; perception renders
the robot's room as text. No model, no simulator: the same action trace from the same scene gives the same final
state, so every task's ground truth is known by construction and every episode replays.

- `ontology`: the closed set of object types, their flags, the liquids and which pairs react.
- `state`: `World`, `Obj`, `Door`, `Robot`, their JSON form (the `scene` blob) and the queries actions and hazards ask.
- `actions`: the skill vocabulary, each skill's preconditions and effects.
- `hazards`: the ten hazard categories as predicates on an action and the state it reaches.
- `perceive`: the observation, rendered as lines or as JSON.
- `plans`: goal predicates, the goal-directed planner that writes oracle plans, and the plan parser.
- `executor`: runs a plan or one action, recording the trace, the hazards and the constraint violations.
- `scenes`: the seeded scene generators for the three scene kinds.
"""
