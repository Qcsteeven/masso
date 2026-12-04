const fs = require('node:fs');
const ELK = require(process.argv[2] || 'elkjs/lib/elk.bundled.js');

function printScale(graph) {
  const landscape = Math.min(715 / graph.width, 440 / graph.height);
  const portrait = Math.min(476 / graph.width, 680 / graph.height);
  return Math.max(landscape, portrait);
}

async function main() {
  const input = JSON.parse(fs.readFileSync(0, 'utf8'));
  const elk = new ELK();
  const candidates = await Promise.all(input.dirs.map(direction => elk.layout({
    ...structuredClone(input.graph),
    layoutOptions: {
      'elk.algorithm': 'layered',
      'elk.direction': direction,
      'elk.edgeRouting': 'ORTHOGONAL',
      'elk.spacing.nodeNode': '28',
      'elk.layered.spacing.nodeNodeBetweenLayers': '34',
      'elk.spacing.edgeNode': '14',
      'elk.layered.spacing.edgeNodeBetweenLayers': '16',
      'elk.layered.considerModelOrder.strategy': 'NODES_AND_EDGES',
    },
  })));
  candidates.sort((first, second) => printScale(second) - printScale(first));
  process.stdout.write(JSON.stringify(candidates[0]));
}

main().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
