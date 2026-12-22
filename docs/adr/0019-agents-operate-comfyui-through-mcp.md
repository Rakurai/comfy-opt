# Agents operate ComfyUI directly through Artokun’s MCP server

The facade reduced live node definitions to widget and link data, then inferred randomness from input names and a UI control flag. Even perfect identification of a seed would leave the experimental question unanswered. A downstream detail pass and an upstream composition pass can both use seeds while only one should vary.

We chose agents equipped with upstream tools and skills for discovery and execution. Giving agents discovery alone would leave us maintaining a second implementation of the operational knowledge the server and skills already supply. Optimus still governs the work. Permissions, budgets and independent evidence checks must withstand an agent making a mistake.

All configured models are locally owned and trusted. We separate responsibilities to avoid bias. Requiring a privacy sandbox for every upstream tool that can read a file would add a second integration problem without serving that goal.

An independent executor keeps rendered outcomes out of the builder's context while allowing agents to operate ComfyUI. Standalone runs incur model work even without observation. Optimus owns the runtime for both execution and isolated vision observation so the plugin needs no second model client. The host contract and evidence mechanisms still need agreement.
