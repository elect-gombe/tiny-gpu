# otok.py, in the folder with tb.v: the token o k: what the programs wrote goes into o<k>.hex
t=open('tb.v',newline='').read(); a='else if (tok == "j") begin'; assert t.count(a)==1
t=t.replace(a,'else if (tok == "o") begin r = $fscanf(f, "%d", a); settle; $writememh($sformatf("o%0d.hex", a), mem.mem, 32\'h20000, 32\'h2efff); end\n                '+a); open('tb.v','w',newline='').write(t)
