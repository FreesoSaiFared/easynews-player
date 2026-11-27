-- VLC 3.x Lua extension: import a search through the localhost bridge.
local bridge = 'http://127.0.0.1:18773'
local dialog, query, status

function descriptor()
    return { title = 'Easynews Search', version = '0.2.0',
        shortdesc = 'Easynews Search', description = 'Import Easynews search results into VLC',
        capabilities = {} }
end

local function encode(s)
    return (s:gsub('([^A-Za-z0-9%-%._~])', function(c)
        return string.format('%%%02X', string.byte(c))
    end))
end

function activate()
    dialog = vlc.dialog('Easynews Search')
    dialog:add_label('Paste an Easynews advanced-search URL or enter keywords:', 1, 1, 2, 1)
    query = dialog:add_text_input('', 1, 2, 2, 1)
    dialog:add_button('Search and append', import_search, 1, 3, 1, 1)
    dialog:add_button('Close', close, 2, 3, 1, 1)
    status = dialog:add_label('Start easynews_player.py first.', 1, 4, 2, 1)
    dialog:show()
end

function import_search()
    local text = query:get_text()
    if text == '' then status:set_text('Enter a search.'); return end
    status:set_text('Searching…')
    local ok, count = pcall(function()
        local stream = vlc.stream(bridge .. '/playlist.m3u?q=' .. encode(text))
        if not stream then error('Bridge unavailable or search failed.') end
        local header = stream:readline()
        if header ~= '#EXTM3U' then error('Bridge returned no valid playlist.') end
        local items, title = {}, nil
        while true do
            local line = stream:readline()
            if not line then break end
            if line:sub(1, 8) == '#EXTINF:' then
                title = line:match('^#EXTINF:[^,]*,(.*)$')
            elseif line:match('^http://127%.0%.0%.1:18773/stream/[%w_%-]+$') then
                table.insert(items, { path = line, name = title or 'Easynews video' })
                title = nil
            end
        end
        if #items > 0 then vlc.playlist.enqueue(items) end
        return #items
    end)
    if ok then status:set_text(string.format('%d videos added. Open the playlist (Ctrl+L).', count))
    else status:set_text('Search failed. Check bridge, credentials and URL.'); vlc.msg.warn('Easynews import failed') end
end

function deactivate()
    if dialog then dialog:delete(); dialog = nil end
end

function close()
    vlc.deactivate()
end
