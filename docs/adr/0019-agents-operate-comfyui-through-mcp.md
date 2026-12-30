# Agents operate ComfyUI directly through Artokun’s MCP server

Superseded by [C5](../PRD.md). Rendering now uses the native ComfyUI API. The following records historical reasoning.

A downstream detail pass and an upstream composition pass can both use seeds while only one should vary. An agent can inspect their interfaces and connections and choose which randomness to vary for the experiment.

Agents use upstream tools and skills for discovery, conversion and execution. Optimus commissions the roles and owns the runtime. Separate assignments help each role concentrate on its judgment.

The executor reports what each sample produced. Standalone runs incur model work even without observation. Optimus commissions the observer for questions that require judgment about an image.
