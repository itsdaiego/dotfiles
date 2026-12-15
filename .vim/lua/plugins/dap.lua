return {
  {
    "mfussenegger/nvim-dap",
    dependencies = {
      "theHamsta/nvim-dap-virtual-text",
      "nvim-telescope/telescope-dap.nvim",
      "rcarriga/nvim-dap-ui",
      "nvim-neotest/nvim-nio",
      "mfussenegger/nvim-dap-python",
      "nvim-treesitter/nvim-treesitter",
      "jay-babu/mason-nvim-dap.nvim",
    },
    keys = {
      { "<Leader>dc", function() require("dap").continue() end, desc = "Debug: Continue" },
      { "<Leader>dn", function() require("dap").step_over() end, desc = "Debug: Step Over" },
      { "<Leader>dN", function() require("dap").step_into() end, desc = "Debug: Step Into" },
      { "<Leader>do", function() require("dap").step_out() end, desc = "Debug: Step Out" },
      { "<Leader>db", function() require("dap").toggle_breakpoint() end, desc = "Debug: Toggle Breakpoint" },
      { "<Leader>dB", function() require("dap").set_breakpoint(vim.fn.input("Breakpoint condition: ")) end, desc = "Debug: Set Conditional Breakpoint" },
      { "<Leader>dr", function() require("dap").repl.open() end, desc = "Debug: Open REPL" },
      { "<Leader>dl", function() require("dap").run_last() end, desc = "Debug: Run Last" },
      { "<Leader>du", function() require("dapui").toggle() end, desc = "Debug: Toggle UI" },
      { "<Leader>tn", function()
        local dap = require('dap')
        require('dap.test_detection').run_nearest_test(dap)
      end, desc = "Debug: Run Nearest Test" },
    },
    config = function()
      local dap, dapui = require("dap"), require("dapui")

      require("nvim-dap-virtual-text").setup({
        enabled = true,
        enabled_commands = true,
        highlight_changed_variables = true,
        highlight_new_as_changed = true,
        show_stop_reason = true,
        commented = false,
        only_first_definition = true,
        all_references = false,
        clear_on_continue = false,
        display_callback = function(variable, buf, stackframe, node, options)
          if variable.type == '' then
            return ''
          end
          if options.virt_text_pos == 'inline' then
            return ' = ' .. variable.value
          else
            return variable.name .. ' = ' .. variable.value
          end
        end,
        virt_text_pos = 'eol',
        all_frames = false,
        virt_lines = false,
        virt_text_win_col = nil
      })

      -- Setup mason-nvim-dap without automatic installation (Mason handles that)
      require("mason-nvim-dap").setup({
        automatic_installation = false,
        handlers = {},
      })

      -- Configure Python adapter using Mason's debugpy-adapter wrapper
      local mason_path = vim.fn.stdpath("data") .. "/mason/bin/debugpy-adapter"
      dap.adapters.python = {
        type = "executable",
        command = mason_path,
        args = {},
      }

      -- Configure JavaScript/TypeScript adapters using Mason's js-debug-adapter
      local js_debug_path = vim.fn.stdpath("data") .. "/mason/packages/js-debug-adapter/js-debug/src/dapDebugServer.js"
      dap.adapters["pwa-node"] = {
        type = "server",
        host = "localhost",
        port = "${port}",
        executable = {
          command = "node",
          args = { js_debug_path, "${port}" },
        },
      }
      dap.adapters["pwa-chrome"] = dap.adapters["pwa-node"]
      dap.adapters["node2"] = dap.adapters["pwa-node"]
      dap.adapters["node"] = dap.adapters["pwa-node"]

      local delve_path = vim.fn.stdpath("data") .. "/mason/bin/dlv"
      dap.adapters.delve = {
        type = "server",
        port = "${port}",
        executable = {
          command = delve_path,
          args = { "dap", "-l", "127.0.0.1:${port}" },
        },
      }
      dap.adapters.go = dap.adapters.delve

      -- Use Mason's CodeLLDB adapter for C, C++, and Rust.
      local codelldb_path = vim.fn.stdpath("data") .. "/mason/bin/codelldb"
      dap.adapters.codelldb = {
        type = "server",
        port = "${port}",
        executable = {
          command = codelldb_path,
          args = { "--port", "${port}" },
        },
      }
      local codelldb_config = {
        {
          type = "codelldb",
          request = "launch",
          name = "Launch executable",
          program = function()
            return vim.fn.input("Path to executable: ", vim.fn.getcwd() .. "/", "file")
          end,
          cwd = "${workspaceFolder}",
          stopOnEntry = false,
        },
      }
      dap.configurations.c = vim.deepcopy(codelldb_config)
      dap.configurations.cpp = vim.deepcopy(codelldb_config)
      dap.configurations.rust = vim.deepcopy(codelldb_config)

      -- Basic JavaScript/TypeScript configurations (will be extended by dap.javascript.setup)
      -- Create separate tables for each filetype to avoid duplicate entries
      local base_js_config = {
        {
          type = "pwa-node",
          request = "launch",
          name = "Launch file",
          program = "${file}",
          cwd = "${workspaceFolder}",
        },
      }
      dap.configurations.javascript = vim.deepcopy(base_js_config)
      dap.configurations.typescript = vim.deepcopy(base_js_config)
      dap.configurations.javascriptreact = vim.deepcopy(base_js_config)
      dap.configurations.typescriptreact = vim.deepcopy(base_js_config)

      -- Use Mason's debugpy adapter for the debugger itself.
      -- The debug target interpreter is resolved per configuration elsewhere.
      local debugpy_adapter = vim.fn.stdpath("data") .. "/mason/bin/debugpy-adapter"
      require('dap-python').setup(debugpy_adapter)
      
      -- Defer custom setup calls to add additional configurations (like the Telescope process picker)
      vim.defer_fn(function()
        -- Custom configurations for JavaScript (adds the filterable attach for backend services)
        require('dap.javascript').setup(dap)
        
        -- Custom configurations for Python and Go
        require('dap.python').setup(dap)
        require('dap.go').setup(dap)
      end, 100)

      dapui.setup({
        layouts = {
          { elements = {
              { id = "scopes", size = 0.3 },
              { id = "repl", size = 0.3 },
            },
            position = "left",
            size = 60
          },
          { elements = {
              { id = "breakpoints", size = 0.20 },
              { id = "console", size = 0.80 },
            },
            position = "bottom",
            size = 40
          }
        },
        force_buffers = true,
      })

      dap.listeners.after.event_initialized['dapui_config'] = function()
        vim.notify("Debug session started", vim.log.levels.INFO)
        dapui.open()
      end

      local function close_dapui()
        dapui.close()
        vim.cmd('silent! lua require("nvim-dap-virtual-text").refresh()')
      end

      dap.listeners.after.event_exited["dapui_config"] = close_dapui
      dap.listeners.after.disconnect["dapui_config"] = close_dapui

      dap.set_log_level('DEBUG')
      dap.defaults.fallback.exception_breakpoints = {}

      dap.listeners.after.event_exited['test_exit'] = function(_, body)
        local exit_code = body.exitCode or 0
        vim.notify(exit_code ~= 0 and "Test failed with exit code: " .. tostring(exit_code) or "Test completed successfully",
                  exit_code ~= 0 and vim.log.levels.WARN or vim.log.levels.INFO)
      end

      vim.fn.sign_define('DapBreakpoint', {text='🛑', texthl='', linehl='', numhl=''})
      vim.fn.sign_define('DapBreakpointCondition', {text='🔍', texthl='', linehl='', numhl=''})
      vim.fn.sign_define('DapBreakpointRejected', {text='🛑', texthl='', linehl='', numhl=''})
      vim.fn.sign_define('DapStopped', {text='🔥', texthl='', linehl='', numhl=''})

      -- Load telescope-dap extension with error handling and deferral
      vim.defer_fn(function()
        local ok, telescope = pcall(require, 'telescope')
        if ok then
          local ext_ok, err = pcall(telescope.load_extension, 'dap')
          if not ext_ok then
            vim.notify("Failed to load telescope-dap extension: " .. tostring(err), vim.log.levels.WARN)
          end
        else
          vim.notify("Telescope not available, skipping dap extension", vim.log.levels.DEBUG)
        end
      end, 100)
    end,
  }
}
