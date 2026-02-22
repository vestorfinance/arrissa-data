# TMP Parameter Value Plan (MT5 & TradeLocker)

## Purpose
Make TMP search and tool discovery return:
- All required parameters for each tool
- The valid values for each parameter (where applicable)
- Human-friendly descriptions for each parameter
- Mode-specific requirements (e.g., legacy/expanded for MT5)

## Current Issues
- TMP only returns parameter names, not valid values or allowed enums
- LLM/agent cannot guide user on what to enter for e.g. `profit`, `action`, `timeframe`, etc.
- Some parameter descriptions are missing or too generic
- No clear mapping between API-level requirements and TMP tool registry

## MT5 TMP (mt5_tmp_seed_tools.py)
### Problems
- Parameters like `profit`, `filter_profit`, `action`, `timeframe`, `rangeType`, etc. do not expose their valid values in TMP search
- No enum or value hints for timeframe (M1, M5, ...), profit (today, this-week, ...), action (BUY, SELL, ...), etc.
- Some tools have ambiguous or overlapping parameter descriptions

### Solution Plan
1. **Audit all MT5 MCP and TMP tools**
   - List every parameter for every tool
   - For each, specify:
     - Required/optional
     - Valid values (enum, range, format)
     - Description
2. **Update mt5_tmp_seed_tools.py**
   - For each tool, add a `parameter_values` dict:
     - Key: parameter name
     - Value: list of valid values (or format/range description)
   - Add/expand `parameters` dict to include human-friendly descriptions
   - Ensure all enums (e.g., timeframe, profit, action) are present
   - Remove ambiguity and overlap
3. **Update TMP search response**
   - When returning a tool, include:
     - `parameters`: {name: description}
     - `parameter_values`: {name: [valid values] or format}
   - If a parameter is free-form (e.g., symbol), say so
   - If a parameter is an enum, list all valid values
4. **Test**
   - TMP search for each tool returns all required info for LLM/agent to guide user
   - No more guessing or missing value hints

## TradeLocker TMP (tmp_seed_tools.py)
### Problems
- Same as above: parameters like `profit`, `action`, `timeframe`, `impact`, etc. do not expose valid values
- Some parameter descriptions are missing or unclear

### Solution Plan
1. **Audit all TradeLocker MCP and TMP tools**
   - List every parameter for every tool
   - For each, specify:
     - Required/optional
     - Valid values (enum, range, format)
     - Description
2. **Update tmp_seed_tools.py**
   - For each tool, add a `parameter_values` dict:
     - Key: parameter name
     - Value: list of valid values (or format/range description)
   - Add/expand `parameters` dict to include human-friendly descriptions
   - Ensure all enums (e.g., profit, action, timeframe, impact) are present
   - Remove ambiguity and overlap
3. **Update TMP search response**
   - When returning a tool, include:
     - `parameters`: {name: description}
     - `parameter_values`: {name: [valid values] or format}
   - If a parameter is free-form (e.g., symbol), say so
   - If a parameter is an enum, list all valid values
4. **Test**
   - TMP search for each tool returns all required info for LLM/agent to guide user
   - No more guessing or missing value hints

## Example (MT5)
```json
{
  "name": "mt5_get_profit_summary",
  "parameters": {
    "profit": "Period for profit summary"
  },
  "parameter_values": {
    "profit": ["today", "last-hour", "this-week", "this-month", "last-7days", "last-30days"]
  }
}
```

## Example (TradeLocker)
```json
{
  "name": "get_account_details",
  "parameters": {
    "field": "Return only a specific field (e.g. balance, equity, unrealizedPl)"
  },
  "parameter_values": {
    "field": ["balance", "equity", "margin", "unrealizedPl", "freeMargin"]
  }
}
```

## Next Steps
- [ ] Audit all MT5 MCP and TMP tools, fill out parameter/values table
- [ ] Audit all TradeLocker MCP and TMP tools, fill out parameter/values table
- [ ] Update both seed files with new structure
- [ ] Update TMP search response to include `parameter_values`
- [ ] Test and verify
