local HttpService = game:GetService("HttpService")
local Selection = game:GetService("Selection")
local ChangeHistoryService = game:GetService("ChangeHistoryService")
local CollectionService = game:GetService("CollectionService")
local LogService = game:GetService("LogService")
local RunService = game:GetService("RunService")
local StudioService = game:GetService("StudioService")

local PLUGIN_VERSION = "0.4.1"
local PROTOCOL_VERSION = 3
local BRIDGE_URL = "http://127.0.0.1:37641"
local POLL_INTERVAL_SECONDS = 0.5
local MAX_LOG_ENTRIES = 250
local CAPABILITIES = {
	"batch",
	"create_instance",
	"delete_instance_confirmed",
	"doctor",
	"duplicate_instance",
	"ensure_folder",
	"find_instances",
	"get_attributes",
	"get_children",
	"get_descendants",
	"get_logs",
	"get_properties",
	"get_selection",
	"get_source",
	"get_tags",
	"get_tree",
	"move_instance",
	"play_control",
	"play_test",
	"rename_instance",
	"select",
	"set_attributes",
	"set_properties",
	"set_source",
	"snapshot",
	"tags",
	"undo_waypoints",
	"upsert_instance",
	"upsert_script",
	"typed_path_segments",
}

local toolbar = plugin:CreateToolbar("Agent Bridge")
local toggleButton = toolbar:CreateButton(
	"Agent Bridge",
	"Connect to the local Studio Agent Bridge",
	"rbxasset://textures/StudioSharedUI/plugin_icon.png"
)

local enabled = true
local polling = false
local logEntries = {}

LogService.MessageOut:Connect(function(message, messageType)
	table.insert(logEntries, {
		message = message,
		messageType = tostring(messageType),
		timestamp = os.time(),
	})

	if #logEntries > MAX_LOG_ENTRIES then
		table.remove(logEntries, 1)
	end
end)

local function splitPath(path)
	if typeof(path) == "table" then
		return path
	end

	local segments = {}

	for segment in string.gmatch(path, "[^/%.]+") do
		table.insert(segments, segment)
	end

	return segments
end

local function parsePathSegment(segment)
	local name, className = string.match(segment, "^(.-)<([%w_]+)>$")

	if name and name ~= "" and className and className ~= "" then
		return name, className
	end

	return segment, nil
end

local function findChild(parent, segment)
	local name, className = parsePathSegment(segment)

	if not className then
		return parent:FindFirstChild(name)
	end

	for _, child in parent:GetChildren() do
		if child.Name == name and child.ClassName == className then
			return child
		end
	end

	return nil
end

local function findPath(path)
	if path == nil or path == "" or path == "game" then
		return game
	end

	local segments = splitPath(path)
	local current = game

	if #segments == 0 then
		return game
	end

	for index, segment in segments do
		local segmentName, segmentClassName = parsePathSegment(segment)

		if index == 1 then
			local ok, service = pcall(function()
				return game:GetService(segmentName)
			end)

			if ok and service and (not segmentClassName or service.ClassName == segmentClassName) then
				current = service
			else
				current = findChild(current, segment)
			end
		else
			current = current and findChild(current, segment)
		end

		if not current then
			return nil
		end
	end

	return current
end

local function getOrCreateChild(parent, className, name)
	for _, child in parent:GetChildren() do
		if child.Name == name and child.ClassName == className then
			return child, false
		end
	end

	local child = Instance.new(className)
	child.Name = name
	child.Parent = parent

	return child, true
end

local function convertValue(value)
	if typeof(value) ~= "table" or not value["$type"] then
		return value
	end

	local valueType = value["$type"]
	local rawValue = value.value

	if valueType == "Vector3" then
		return Vector3.new(rawValue[1], rawValue[2], rawValue[3])
	end

	if valueType == "Vector2" then
		return Vector2.new(rawValue[1], rawValue[2])
	end

	if valueType == "Color3" then
		if value.mode == "rgb" then
			return Color3.fromRGB(rawValue[1], rawValue[2], rawValue[3])
		end

		return Color3.new(rawValue[1], rawValue[2], rawValue[3])
	end

	if valueType == "UDim2" then
		return UDim2.new(rawValue[1], rawValue[2], rawValue[3], rawValue[4])
	end

	if valueType == "UDim" then
		return UDim.new(rawValue[1], rawValue[2])
	end

	if valueType == "CFrame" then
		return CFrame.new(table.unpack(rawValue))
	end

	if valueType == "BrickColor" then
		if value.name then
			return BrickColor.new(value.name)
		end

		return BrickColor.new(value.number)
	end

	if valueType == "Enum" then
		return Enum[value.enumType][value.name]
	end

	return value
end

local function setProperties(instance, properties, options)
	local errors = {}

	for propertyName, propertyValue in properties or {} do
		local ok, errorMessage = pcall(function()
			instance[propertyName] = convertValue(propertyValue)
		end)

		if not ok then
			if options and options.ignoreErrors then
				errors[propertyName] = tostring(errorMessage)
			else
				error("Failed to set property " .. propertyName .. ": " .. tostring(errorMessage), 0)
			end
		end
	end

	return errors
end

local function setAttributes(instance, attributes)
	for attributeName, attributeValue in attributes or {} do
		instance:SetAttribute(attributeName, convertValue(attributeValue))
	end
end

local function serializeValue(value)
	local valueType = typeof(value)

	if valueType == "Vector3" then
		return {
			["$type"] = "Vector3",
			value = { value.X, value.Y, value.Z },
		}
	end

	if valueType == "Vector2" then
		return {
			["$type"] = "Vector2",
			value = { value.X, value.Y },
		}
	end

	if valueType == "Color3" then
		return {
			["$type"] = "Color3",
			mode = "rgb",
			value = {
				math.floor(value.R * 255 + 0.5),
				math.floor(value.G * 255 + 0.5),
				math.floor(value.B * 255 + 0.5),
			},
		}
	end

	if valueType == "UDim2" then
		return {
			["$type"] = "UDim2",
			value = {
				value.X.Scale,
				value.X.Offset,
				value.Y.Scale,
				value.Y.Offset,
			},
		}
	end

	if valueType == "UDim" then
		return {
			["$type"] = "UDim",
			value = { value.Scale, value.Offset },
		}
	end

	if valueType == "CFrame" then
		return {
			["$type"] = "CFrame",
			value = { value:GetComponents() },
		}
	end

	if valueType == "EnumItem" then
		local enumType = string.match(tostring(value.EnumType), "Enum%.(.+)") or tostring(value.EnumType)

		return {
			["$type"] = "Enum",
			enumType = enumType,
			name = value.Name,
		}
	end

	if valueType == "BrickColor" then
		return {
			["$type"] = "BrickColor",
			name = value.Name,
			number = value.Number,
		}
	end

	return value
end

local function summarizeInstance(instance)
	return {
		name = instance.Name,
		className = instance.ClassName,
		path = instance:GetFullName(),
	}
end

local function collectTree(instance, depth, maxDepth, maxChildren)
	local node = summarizeInstance(instance)

	if depth >= maxDepth then
		return node
	end

	local children = instance:GetChildren()
	local childNodes = {}
	local count = math.min(#children, maxChildren)

	for index = 1, count do
		table.insert(childNodes, collectTree(children[index], depth + 1, maxDepth, maxChildren))
	end

	node.children = childNodes
	node.truncated = #children > count

	return node
end

local function ensureFolder(path)
	local segments = splitPath(path)
	assert(#segments > 0, "Folder path cannot be empty")

	local current = game

	for index, segment in segments do
		if index == 1 then
			local serviceOk, service = pcall(function()
				return game:GetService(segment)
			end)

			if serviceOk and service then
				current = service
			else
				current = getOrCreateChild(current, "Folder", segment)
			end
		else
			current = getOrCreateChild(current, "Folder", segment)
		end
	end

	return current
end

local function isScriptLike(instance)
	return instance:IsA("LuaSourceContainer")
end

local mutatingCommandTypes = {
	add_tag = true,
	batch = true,
	clear_logs = true,
	create_instance = true,
	delete_instance = true,
	delete_instances_matching = true,
	duplicate_instance = true,
	ensure_folder = true,
	move_instance = true,
	remove_tag = true,
	rename_instance = true,
	set_attributes = true,
	set_properties = true,
	set_source = true,
	upsert_instance = true,
	upsert_script = true,
}

local function isMutatingCommand(command)
	return mutatingCommandTypes[command.type] == true
end

local function executeWithHistory(command, callback)
	if not isMutatingCommand(command) then
		return callback()
	end

	local label = "Agent Bridge: " .. tostring(command.type)
	pcall(function()
		ChangeHistoryService:SetWaypoint(label .. " begin")
	end)

	local ok, dataOrError = pcall(callback)

	pcall(function()
		ChangeHistoryService:SetWaypoint(label .. " end")
	end)

	if not ok then
		error(dataOrError, 0)
	end

	return dataOrError
end

local function cloneInstance(instance, parent, name)
	local clone = instance:Clone()
	clone.Name = name or (instance.Name .. " Copy")
	clone.Parent = parent or instance.Parent

	return clone
end

local function collectLogs(limit)
	local count = math.min(limit or 50, #logEntries)
	local startIndex = #logEntries - count + 1
	local results = {}

	for index = startIndex, #logEntries do
		table.insert(results, logEntries[index])
	end

	return results
end

local function matchesFilters(instance, filters)
	filters = filters or {}

	if filters.name and instance.Name ~= filters.name then
		return false
	end

	if filters.nameContains and not string.find(instance.Name, filters.nameContains, 1, true) then
		return false
	end

	if filters.className and instance.ClassName ~= filters.className then
		return false
	end

	if filters.isA and not instance:IsA(filters.isA) then
		return false
	end

	if filters.tag and not CollectionService:HasTag(instance, filters.tag) then
		return false
	end

	if filters.pathContains and not string.find(instance:GetFullName(), filters.pathContains, 1, true) then
		return false
	end

	for attributeName, expectedValue in filters.attributes or {} do
		if instance:GetAttribute(attributeName) ~= convertValue(expectedValue) then
			return false
		end
	end

	return true
end

local function summarizeSearchResult(instance, options)
	local summary = summarizeInstance(instance)

	if options.includeAttributes then
		local attributes = {}

		for attributeName, attributeValue in instance:GetAttributes() do
			attributes[attributeName] = serializeValue(attributeValue)
		end

		summary.attributes = attributes
	end

	if options.includeTags then
		summary.tags = CollectionService:GetTags(instance)
	end

	if options.includeSourceLength and isScriptLike(instance) then
		summary.sourceLength = string.len(instance.Source)
	end

	return summary
end

local function collectMatches(root, filters, options)
	local maxResults = math.clamp(options.maxResults or 200, 1, 5000)
	local results = {}
	local visited = 0

	local function visit(instance)
		if #results >= maxResults then
			return
		end

		visited += 1

		if (options.includeRoot or instance ~= root) and matchesFilters(instance, filters) then
			table.insert(results, summarizeSearchResult(instance, options))
		end

		for _, child in instance:GetChildren() do
			if #results >= maxResults then
				break
			end

			visit(child)
		end
	end

	visit(root)

	return {
		root = root:GetFullName(),
		visited = visited,
		count = #results,
		truncated = #results >= maxResults,
		instances = results,
	}
end

local function summarizeLogs(logs)
	local summary = {
		total = #logs,
		errors = 0,
		warnings = 0,
	}

	for _, entry in logs do
		local messageType = tostring(entry.messageType)

		if string.find(messageType, "Error") then
			summary.errors += 1
		elseif string.find(messageType, "Warning") then
			summary.warnings += 1
		end
	end

	return summary
end

local DEFAULT_SNAPSHOT_PROPERTIES = {
	"Anchored",
	"BackgroundColor3",
	"BackgroundTransparency",
	"BrickColor",
	"CanCollide",
	"CFrame",
	"Color",
	"Enabled",
	"IgnoreGuiInset",
	"Material",
	"Orientation",
	"Position",
	"ResetOnSpawn",
	"Size",
	"Text",
	"TextColor3",
	"TextScaled",
	"Transparency",
	"Value",
	"Visible",
}

local function getPropertySnapshot(instance, propertyNames)
	local properties = {}

	for _, propertyName in propertyNames or DEFAULT_SNAPSHOT_PROPERTIES do
		local ok, value = pcall(function()
			return instance[propertyName]
		end)

		if ok and value ~= nil then
			properties[propertyName] = serializeValue(value)
		end
	end

	return properties
end

local function collectSnapshot(instance, depth, maxDepth, maxChildren, options)
	local node = summarizeInstance(instance)
	local attributes = {}

	for attributeName, attributeValue in instance:GetAttributes() do
		attributes[attributeName] = serializeValue(attributeValue)
	end

	node.attributes = attributes
	node.tags = CollectionService:GetTags(instance)
	node.properties = getPropertySnapshot(instance, options.properties)

	if options.includeSource and isScriptLike(instance) then
		node.source = instance.Source
		node.sourceLength = string.len(instance.Source)
	elseif isScriptLike(instance) then
		node.sourceLength = string.len(instance.Source)
	end

	if depth >= maxDepth then
		return node
	end

	local children = instance:GetChildren()
	local childNodes = {}
	local count = math.min(#children, maxChildren)

	for index = 1, count do
		table.insert(childNodes, collectSnapshot(children[index], depth + 1, maxDepth, maxChildren, options))
	end

	node.children = childNodes
	node.truncated = #children > count

	return node
end

local function getRunState()
	return {
		isEdit = RunService:IsEdit(),
		isRunning = RunService:IsRunning(),
		isRunMode = RunService:IsRunMode(),
		isStudio = RunService:IsStudio(),
	}
end

local function getStatus()
	local selected = Selection:Get()
	local studioLocaleOk, studioLocale = pcall(function()
		return StudioService.StudioLocaleId
	end)

	return {
		pluginVersion = PLUGIN_VERSION,
		protocolVersion = PROTOCOL_VERSION,
		capabilities = CAPABILITIES,
		runState = getRunState(),
		selectionCount = #selected,
		studioLocale = studioLocaleOk and studioLocale or nil,
	}
end

local function executeCommand(command)
	local commandType = command.type
	local payload = command.payload or {}

	if commandType == "ping" then
		return {
			message = "pong",
			pluginVersion = PLUGIN_VERSION,
			protocolVersion = PROTOCOL_VERSION,
		}
	end

	if commandType == "status" or commandType == "doctor" then
		return getStatus()
	end

	if commandType == "snapshot" then
		local instance = findPath(payload.path or "game")
		assert(instance, "Instance not found: " .. tostring(payload.path))

		return {
			snapshotVersion = 1,
			root = collectSnapshot(instance, 0, payload.maxDepth or 4, payload.maxChildren or 100, {
				includeSource = payload.includeSource == true,
				properties = payload.properties,
			}),
		}
	end

	if commandType == "create_instance" then
		local parent = findPath(payload.parent or "Workspace")
		assert(parent, "Parent not found: " .. tostring(payload.parent))

		local instance = Instance.new(payload.className)
		instance.Name = payload.name or payload.className
		local propertyErrors = setProperties(instance, payload.properties, {
			ignoreErrors = payload.ignorePropertyErrors == true or payload.ignoreErrors == true,
		})
		instance.Parent = parent

		if payload.select then
			Selection:Set({ instance })
		end

		return {
			path = instance:GetFullName(),
			className = instance.ClassName,
			propertyErrors = next(propertyErrors) and propertyErrors or nil,
		}
	end

	if commandType == "upsert_instance" then
		local parent = findPath(payload.parent or "Workspace")
		assert(parent, "Parent not found: " .. tostring(payload.parent))

		local instance, created = getOrCreateChild(parent, payload.className, payload.name or payload.className)
		local propertyErrors = setProperties(instance, payload.properties, {
			ignoreErrors = payload.ignorePropertyErrors == true or payload.ignoreErrors == true,
		})
		setAttributes(instance, payload.attributes)

		if payload.select then
			Selection:Set({ instance })
		end

		return {
			path = instance:GetFullName(),
			className = instance.ClassName,
			created = created,
			propertyErrors = next(propertyErrors) and propertyErrors or nil,
		}
	end

	if commandType == "ensure_folder" then
		local folder = ensureFolder(payload.path)

		if payload.select then
			Selection:Set({ folder })
		end

		return {
			path = folder:GetFullName(),
			className = folder.ClassName,
		}
	end

	if commandType == "set_properties" then
		local instance = findPath(payload.path)
		assert(instance, "Instance not found: " .. tostring(payload.path))

		local propertyErrors = setProperties(instance, payload.properties, {
			ignoreErrors = payload.ignorePropertyErrors == true or payload.ignoreErrors == true,
		})

		return {
			path = instance:GetFullName(),
			className = instance.ClassName,
			propertyErrors = next(propertyErrors) and propertyErrors or nil,
		}
	end

	if commandType == "set_attributes" then
		local instance = findPath(payload.path)
		assert(instance, "Instance not found: " .. tostring(payload.path))

		setAttributes(instance, payload.attributes)

		return {
			path = instance:GetFullName(),
			className = instance.ClassName,
		}
	end

	if commandType == "rename_instance" then
		local instance = findPath(payload.path)
		assert(instance, "Instance not found: " .. tostring(payload.path))
		assert(type(payload.name) == "string" and payload.name ~= "", "New name is required")

		local oldPath = instance:GetFullName()
		instance.Name = payload.name

		if payload.select then
			Selection:Set({ instance })
		end

		return {
			oldPath = oldPath,
			path = instance:GetFullName(),
			className = instance.ClassName,
		}
	end

	if commandType == "move_instance" then
		local instance = findPath(payload.path)
		local parent = findPath(payload.parent)
		assert(instance, "Instance not found: " .. tostring(payload.path))
		assert(parent, "Parent not found: " .. tostring(payload.parent))

		local oldPath = instance:GetFullName()
		instance.Parent = parent

		if payload.select then
			Selection:Set({ instance })
		end

		return {
			oldPath = oldPath,
			path = instance:GetFullName(),
			className = instance.ClassName,
		}
	end

	if commandType == "duplicate_instance" then
		local instance = findPath(payload.path)
		local parent = payload.parent and findPath(payload.parent) or instance and instance.Parent
		assert(instance, "Instance not found: " .. tostring(payload.path))
		assert(parent, "Parent not found: " .. tostring(payload.parent))

		local clone = cloneInstance(instance, parent, payload.name)

		if payload.select then
			Selection:Set({ clone })
		end

		return {
			path = clone:GetFullName(),
			className = clone.ClassName,
		}
	end

	if commandType == "delete_instance" then
		assert(payload.confirm == "DELETE", "delete_instance requires confirm = DELETE")

		local instance = findPath(payload.path)
		assert(instance, "Instance not found: " .. tostring(payload.path))

		local oldPath = instance:GetFullName()
		local className = instance.ClassName
		instance:Destroy()

		return {
			path = oldPath,
			className = className,
			deleted = true,
		}
	end

	if commandType == "delete_instances_matching" then
		assert(payload.confirm == "DELETE_MATCHES", "delete_instances_matching requires confirm = DELETE_MATCHES")

		local parent = findPath(payload.parent)
		assert(parent, "Parent not found: " .. tostring(payload.parent))
		assert(parent ~= game, "Refusing to delete matches from game root")

		local filters = payload.filters or {}
		assert(
			filters.name or filters.nameContains or filters.className or filters.isA or filters.tag,
			"At least one specific filter is required"
		)

		local maxDeletes = math.clamp(payload.maxDeletes or 1, 1, 50)
		local matches = collectMatches(parent, filters, {
			maxResults = maxDeletes + 1,
			includeRoot = payload.includeRoot == true,
			includeAttributes = false,
			includeTags = false,
			includeSourceLength = false,
		}).instances

		assert(#matches <= maxDeletes, "Matched more instances than maxDeletes; refine filters or raise maxDeletes")

		local deleted = {}

		for _, match in matches do
			local instance = findPath(match.path .. "<" .. match.className .. ">")

			if instance then
				table.insert(deleted, {
					path = instance:GetFullName(),
					className = instance.ClassName,
				})
				instance:Destroy()
			end
		end

		return {
			parent = parent:GetFullName(),
			deleted = deleted,
			count = #deleted,
		}
	end

	if commandType == "upsert_script" then
		local parent = findPath(payload.parent or "ServerScriptService")
		assert(parent, "Parent not found: " .. tostring(payload.parent))

		local className = payload.className or "Script"
		local instance = parent:FindFirstChild(payload.name)

		if not instance or instance.ClassName ~= className then
			instance = Instance.new(className)
			instance.Name = payload.name
			instance.Parent = parent
		end

		instance.Source = payload.source or ""

		if payload.select then
			Selection:Set({ instance })
		end

		return {
			path = instance:GetFullName(),
			className = instance.ClassName,
		}
	end

	if commandType == "set_source" then
		local instance = findPath(payload.path)
		assert(instance, "Instance not found: " .. tostring(payload.path))
		assert(isScriptLike(instance), "Instance is not a script-like source container")

		instance.Source = payload.source or ""

		if payload.select then
			Selection:Set({ instance })
		end

		return {
			path = instance:GetFullName(),
			className = instance.ClassName,
			sourceLength = string.len(instance.Source),
		}
	end

	if commandType == "get_source" then
		local instance = findPath(payload.path)
		assert(instance, "Instance not found: " .. tostring(payload.path))
		assert(isScriptLike(instance), "Instance is not a script-like source container")

		return {
			path = instance:GetFullName(),
			className = instance.ClassName,
			source = instance.Source,
			sourceLength = string.len(instance.Source),
		}
	end

	if commandType == "add_tag" then
		local instance = findPath(payload.path)
		assert(instance, "Instance not found: " .. tostring(payload.path))

		CollectionService:AddTag(instance, payload.tag)

		return {
			path = instance:GetFullName(),
			tags = CollectionService:GetTags(instance),
		}
	end

	if commandType == "remove_tag" then
		local instance = findPath(payload.path)
		assert(instance, "Instance not found: " .. tostring(payload.path))

		CollectionService:RemoveTag(instance, payload.tag)

		return {
			path = instance:GetFullName(),
			tags = CollectionService:GetTags(instance),
		}
	end

	if commandType == "get_tags" then
		local instance = findPath(payload.path)
		assert(instance, "Instance not found: " .. tostring(payload.path))

		return {
			path = instance:GetFullName(),
			tags = CollectionService:GetTags(instance),
		}
	end

	if commandType == "select" then
		local selected = {}

		for _, path in payload.paths or {} do
			local instance = findPath(path)
			if instance then
				table.insert(selected, instance)
			end
		end

		Selection:Set(selected)

		return {
			count = #selected,
		}
	end

	if commandType == "get_selection" then
		local selected = {}

		for _, instance in Selection:Get() do
			table.insert(selected, summarizeInstance(instance))
		end

		return {
			selection = selected,
		}
	end

	if commandType == "get_descendants" then
		local instance = findPath(payload.path or "game")
		assert(instance, "Instance not found: " .. tostring(payload.path))

		return collectMatches(instance, payload.filters or {}, {
			maxResults = payload.maxResults or 500,
			includeRoot = payload.includeRoot == true,
			includeAttributes = payload.includeAttributes == true,
			includeTags = payload.includeTags == true,
			includeSourceLength = payload.includeSourceLength ~= false,
		})
	end

	if commandType == "find_instances" then
		local instance = findPath(payload.root or "game")
		assert(instance, "Instance not found: " .. tostring(payload.root))

		local filters = payload.filters
			or {
				name = payload.name,
				nameContains = payload.nameContains,
				className = payload.className,
				isA = payload.isA,
				tag = payload.tag,
				pathContains = payload.pathContains,
				attributes = payload.attributes,
			}

		return collectMatches(instance, filters, {
			maxResults = payload.maxResults or 200,
			includeRoot = payload.includeRoot == true,
			includeAttributes = payload.includeAttributes == true,
			includeTags = payload.includeTags == true,
			includeSourceLength = payload.includeSourceLength ~= false,
		})
	end

	if commandType == "get_children" then
		local instance = findPath(payload.path or "game")
		assert(instance, "Instance not found: " .. tostring(payload.path))

		local children = {}

		for _, child in instance:GetChildren() do
			table.insert(children, {
				name = child.Name,
				className = child.ClassName,
			})
		end

		return {
			path = instance:GetFullName(),
			children = children,
		}
	end

	if commandType == "get_tree" then
		local instance = findPath(payload.path or "game")
		assert(instance, "Instance not found: " .. tostring(payload.path))

		return collectTree(instance, 0, payload.maxDepth or 3, payload.maxChildren or 80)
	end

	if commandType == "get_properties" then
		local instance = findPath(payload.path)
		assert(instance, "Instance not found: " .. tostring(payload.path))

		local properties = {}

		for _, propertyName in payload.properties or {} do
			local ok, value = pcall(function()
				return instance[propertyName]
			end)

			if ok then
				properties[propertyName] = serializeValue(value)
			else
				properties[propertyName] = {
					error = tostring(value),
				}
			end
		end

		return {
			path = instance:GetFullName(),
			className = instance.ClassName,
			properties = properties,
		}
	end

	if commandType == "get_attributes" then
		local instance = findPath(payload.path)
		assert(instance, "Instance not found: " .. tostring(payload.path))

		local attributes = {}

		for attributeName, attributeValue in instance:GetAttributes() do
			attributes[attributeName] = serializeValue(attributeValue)
		end

		return {
			path = instance:GetFullName(),
			className = instance.ClassName,
			attributes = attributes,
		}
	end

	if commandType == "get_logs" then
		local logs = collectLogs(payload.limit)

		return {
			logs = logs,
			summary = summarizeLogs(logs),
		}
	end

	if commandType == "clear_logs" then
		logEntries = {}

		return {
			cleared = true,
		}
	end

	if commandType == "start_play" then
		if payload.clearLogs then
			logEntries = {}
		end

		local ok, errorMessage = pcall(function()
			RunService:Run()
		end)

		return {
			ok = ok,
			error = not ok and tostring(errorMessage) or nil,
			runState = getRunState(),
		}
	end

	if commandType == "pause_play" then
		local ok, errorMessage = pcall(function()
			RunService:Pause()
		end)

		return {
			ok = ok,
			error = not ok and tostring(errorMessage) or nil,
			runState = getRunState(),
		}
	end

	if commandType == "stop_play" then
		local ok, errorMessage = pcall(function()
			RunService:Stop()
		end)

		return {
			ok = ok,
			error = not ok and tostring(errorMessage) or nil,
			runState = getRunState(),
			logs = payload.includeLogs and collectLogs(payload.logLimit or 50) or nil,
		}
	end

	if commandType == "play_test" then
		local duration = math.clamp(payload.duration or 3, 0.1, 60)
		logEntries = {}

		local started, startError = pcall(function()
			RunService:Run()
		end)

		if started then
			task.wait(duration)
		end

		local stopped, stopError = pcall(function()
			RunService:Stop()
		end)

		local logs = collectLogs(payload.logLimit or 100)

		return {
			started = started,
			startError = not started and tostring(startError) or nil,
			stopped = stopped,
			stopError = not stopped and tostring(stopError) or nil,
			duration = duration,
			runState = getRunState(),
			logs = logs,
			summary = summarizeLogs(logs),
		}
	end

	if commandType == "batch" then
		local results = {}
		local stopOnError = payload.stopOnError ~= false

		for index, childCommand in payload.commands or {} do
			local ok, dataOrError = pcall(function()
				return executeCommand(childCommand)
			end)

			table.insert(results, {
				index = index,
				type = childCommand.type,
				ok = ok,
				data = ok and dataOrError or nil,
				error = not ok and tostring(dataOrError) or nil,
			})

			if not ok and stopOnError then
				error("Batch command failed at index " .. tostring(index) .. ": " .. tostring(dataOrError))
			end
		end

		return {
			results = results,
		}
	end

	error("Unsupported command type: " .. tostring(commandType))
end

local function request(method, path, body)
	local options = {
		Url = BRIDGE_URL .. path,
		Method = method,
		Headers = {
			["Content-Type"] = "application/json",
		},
	}

	if body then
		options.Body = HttpService:JSONEncode(body)
	end

	local response = HttpService:RequestAsync(options)

	if not response.Success then
		error("HTTP " .. tostring(response.StatusCode) .. ": " .. tostring(response.StatusMessage))
	end

	return HttpService:JSONDecode(response.Body)
end

local function postResult(command, ok, dataOrError)
	local payload = {
		id = command.id,
		type = command.type,
		ok = ok,
	}

	if ok then
		payload.data = dataOrError
	else
		payload.error = tostring(dataOrError)
	end

	local resultOk, resultError = pcall(function()
		request("POST", "/result", payload)
	end)

	if not resultOk then
		warn("Failed to post bridge result: " .. tostring(resultError))
	end
end

local function pollOnce()
	local response = request("GET", "/next", nil)
	local command = response.command

	if not command then
		return
	end

	local ok, dataOrError = pcall(function()
		return executeWithHistory(command, function()
			return executeCommand(command)
		end)
	end)

	postResult(command, ok, dataOrError)
end

local function pollLoop()
	if polling then
		return
	end

	polling = true

	while enabled do
		local ok, errorMessage = pcall(pollOnce)

		if not ok then
			warn("Studio Agent Bridge polling failed: " .. tostring(errorMessage))
		end

		task.wait(POLL_INTERVAL_SECONDS)
	end

	polling = false
end

toggleButton.Click:Connect(function()
	enabled = not enabled
	toggleButton:SetActive(enabled)

	if enabled then
		task.spawn(pollLoop)
	end
end)

toggleButton:SetActive(enabled)
task.spawn(pollLoop)

plugin.Unloading:Connect(function()
	enabled = false
end)
